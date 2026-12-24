"""The Brief: a front page built from what is already known. No AI call, no data load.

The page asks for this every few seconds while something is running, and the free database
counts every byte it sends. So each query names the columns it shows: the analysis of a
dataset and the write-up of an investigation are a hundred times larger than their line here.
"""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import and_, case, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.investigation import Investigation
from app.models.sharing import DeliveryChannel
from app.services import goal_service
from app.services.investigation import service as investigations

SHOWN = 7  # the lead and six more
_STUCK_AFTER = timedelta(minutes=30)
_STUCK = "The analysis has not finished in half an hour, so it has probably stopped. Open the dataset and run it again."


def active_insights() -> Any:
    """Not over, not dismissed, and not inside a snooze."""
    now = datetime.now(UTC)
    return and_(
        Insight.retired_at.is_(None),
        Insight.dismissed_at.is_(None),
        or_(Insight.snoozed_until.is_(None), Insight.snoozed_until <= now),
    )


def _order() -> tuple[Any, ...]:
    """The newest day first, and the worst first within a day.

    By severity alone, seven old problems that nobody dismissed would hide every new one.
    If the data itself changed, that comes before the rest: it may explain them.
    """
    return (
        func.date(Insight.created_at).desc(),
        case({"critical": 0, "warning": 1, "info": 2}, value=Insight.severity, else_=3),
        case((Insight.kind == "data_change", 0), else_=1),
        Insight.created_at.desc(),
        Insight.id,
    )


async def linked_investigations(db: AsyncSession, insight_ids: list[uuid.UUID]) -> dict[uuid.UUID, Any]:
    """The investigation to open for each finding: the newest finished one, or one still running."""
    if not insight_ids:
        return {}
    rows = await db.execute(
        select(Investigation.id, Investigation.insight_id, Investigation.title, Investigation.status)
        .where(
            Investigation.insight_id.in_(insight_ids), Investigation.status != "failed",
            investigations.not_abandoned(),
        )
        .order_by(case((Investigation.status == "done", 0), else_=1), Investigation.created_at.desc())
    )
    best: dict[uuid.UUID, Any] = {}
    for row in rows.all():
        best.setdefault(row.insight_id, row)
    return best


async def findings(
    db: AsyncSession, workspace_id: uuid.UUID, *, limit: int, since: datetime | None = None
) -> tuple[list[dict[str, Any]], int]:
    """The first `limit` findings, and how many there are. `since` leaves out what was found before it."""
    query = (
        select(
            Insight.id, Insight.dataset_id, Dataset.name.label("dataset_name"), Insight.kind, Insight.severity,
            Insight.narrative, Insight.evidence_data, Insight.evidence_sql, Insight.created_at,
            func.count().over().label("total"),
        )
        .join(Dataset, Dataset.id == Insight.dataset_id)
        .where(Insight.workspace_id == workspace_id, active_insights())
        .order_by(*_order()).limit(limit)
    )
    if since:
        query = query.where(Insight.created_at > since)
    rows = (await db.execute(query)).all()
    linked = await linked_investigations(db, [r.id for r in rows])
    stories = []
    for r in rows:
        found = linked.get(r.id)
        stories.append({
            "id": str(r.id), "dataset_id": str(r.dataset_id), "dataset_name": r.dataset_name,
            "kind": r.kind, "severity": r.severity, "text": r.narrative, "data": r.evidence_data or {},
            "sql": r.evidence_sql,
            "created_at": r.created_at.isoformat(),
            "investigation_id": str(found.id) if found else None,
            "investigation_title": found.title if found and found.status == "done" else None,
        })
    return stories, rows[0].total if rows else 0


def _stuck(updated_at: datetime) -> bool:
    updated = updated_at if updated_at.tzinfo else updated_at.replace(tzinfo=UTC)
    return datetime.now(UTC) - updated > _STUCK_AFTER


async def build_brief(db: AsyncSession, workspace_id: uuid.UUID) -> dict[str, Any]:
    datasets = (await db.execute(
        select(
            Dataset.id, Dataset.name, Dataset.eda_status, Dataset.refresh_cadence, Dataset.source_error,
            Dataset.updated_at, Dataset.cleaning_report["warnings"].label("warnings"),
            case((Dataset.eda_status == "failed", Dataset.ai_summary)).label("reason"),
        ).where(Dataset.workspace_id == workspace_id).order_by(Dataset.created_at.desc())
    )).all()
    pulses = (await db.execute(
        select(Dataset.id, Dataset.name, Dataset.last_refreshed, Dataset.pulse)
        .where(
            Dataset.workspace_id == workspace_id, Dataset.eda_status == "done",
            Dataset.pulse[("metrics", 0, "key")].as_string().is_not(None),
        ).order_by(Dataset.created_at.desc()).limit(6)
    )).all()
    stories, total = await findings(db, workspace_id, limit=SHOWN)
    recent = (await db.execute(
        investigations.summaries().add_columns(Dataset.name.label("dataset_name"))
        .join(Dataset, Dataset.id == Investigation.dataset_id)
        .where(
            Investigation.workspace_id == workspace_id, Investigation.status != "failed",
            investigations.not_abandoned(),
        ).order_by(Investigation.created_at.desc()).limit(5)
    )).all()

    stopped, notes, processing = [], [], []
    for d in datasets:
        about = {"dataset_id": str(d.id), "dataset_name": d.name}
        if d.eda_status in ("pending", "running"):
            if _stuck(d.updated_at):
                stopped.append({**about, "kind": "failed", "text": _STUCK})
            else:
                processing.append(about)
        elif d.eda_status == "failed":
            stopped.append({**about, "kind": "failed", "text": d.reason or "Analysis stopped before it finished."})
        elif d.warnings:
            notes.append({**about, "kind": "quality", "text": d.warnings[0], "more": len(d.warnings) - 1})

    ready = [d for d in datasets if d.eda_status == "done"]
    return {
        "generated_at": datetime.now(UTC).isoformat(),
        "dataset_count": len(datasets),
        "watching": sum(1 for d in ready if d.refresh_cadence in ("hourly", "daily", "weekly")),
        "lead": stories[0] if stories else None,
        "stories": stories[1:],
        "more_findings": total - len(stories),
        "pulse": [
            {
                "dataset_id": str(p.id), "dataset_name": p.name,
                "loaded_at": p.last_refreshed.isoformat() if p.last_refreshed else None, **p.pulse,
            }
            for p in pulses
        ],
        "investigations": [
            {
                "id": str(i.id), "dataset_id": str(i.dataset_id), "dataset_name": i.dataset_name,
                "title": i.title, "status": i.status, "outcome": i.outcome, "verdict": i.verdict,
                "created_at": i.created_at.isoformat(),
            }
            for i in recent
        ],
        "goals": await goal_service.list_goals(db, workspace_id),
        "attention": (stopped + notes)[:6],
        # The figures shown for these are from the last load that worked. A first load that never
        # worked is under `attention`.
        "sources": [
            {"id": str(d.id), "name": d.name, "error": d.source_error}
            for d in datasets if d.source_error and d.eda_status != "failed"
        ],
        "processing": processing,
        "delivered": bool(await db.scalar(
            select(DeliveryChannel.id)
            .where(DeliveryChannel.workspace_id == workspace_id, DeliveryChannel.active.is_(True)).limit(1)
        )),
    }
