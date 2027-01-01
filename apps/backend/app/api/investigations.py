"""Investigations and the Brief."""

import textwrap
import uuid
from datetime import UTC, date, datetime
from typing import Any, Literal

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field, field_validator
from pydantic_core import PydanticCustomError
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import aliased

from app.api.common import after_answer, ready_dataset
from app.config import settings
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace, get_workspace_to_ask
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.investigation import Investigation
from app.models.sharing import ShareLink
from app.models.user import User, Workspace
from app.services import audit, brief_service, share_service
from app.services.investigation import service

router = APIRouter(tags=["investigations"])


class InvestigationCreate(BaseModel):
    dataset_id: uuid.UUID
    metric: str | None = Field(default=None, max_length=100)
    time_column: str | None = Field(default=None, max_length=255)
    grain: Literal["day", "week", "month"] | None = None
    period: date | None = None
    compare_to: Literal["previous", "year_ago"] = "previous"
    question: str | None = Field(default=None, max_length=2000)  # as long as a question in the chat
    insight_id: uuid.UUID | None = None


class OutcomeUpdate(BaseModel):
    text: str | None

    @field_validator("text")
    @classmethod
    def tidy(cls, value: str | None) -> str | None:
        value = (value or "").replace("\x00", "").strip()
        if len(value) > 500:
            raise PydanticCustomError("outcome", "Keep it to 500 characters.")
        return value or None


class Outcome(BaseModel):
    text: str
    by: str | None = None  # None when that person's account is gone
    at: datetime


class _Investigation(BaseModel):
    id: uuid.UUID
    dataset_id: uuid.UUID
    title: str
    status: str
    verdict: str | None = None
    created_at: datetime
    completed_at: datetime | None = None
    started_by: str | None = None


class InvestigationSummary(_Investigation):
    outcome: str | None = None


class InvestigationDetail(_Investigation):
    outcome: Outcome | None = None
    earlier: list[dict[str, str]] = []
    dataset_name: str
    question: str | None = None
    # What was asked for, so the same investigation can be started again.
    params: dict[str, Any] = {}
    insight_id: uuid.UUID | None = None
    steps: list[dict[str, Any]] = []
    result: dict[str, Any] | None = None
    error: str | None = None


def _summary(row: Any) -> dict[str, Any]:
    """From a row of `service.summaries()`."""
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title,
        "status": "failed" if service.is_abandoned(row) else row.status, "verdict": row.verdict,
        "created_at": row.created_at, "completed_at": row.completed_at, "started_by": row.started_by,
        "outcome": row.outcome,
    }


def _outcome(row: Investigation, by: str | None) -> dict[str, Any] | None:
    return {"text": row.outcome, "by": by, "at": row.outcome_at} if row.outcome else None


@router.get("/brief")
async def get_brief(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await brief_service.build_brief(db, workspace.id)


@router.get("/sources/{dataset_id}/investigate/options")
async def investigate_options(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    return await service.options(db, await ready_dataset(db, dataset_id, workspace))


async def _params(
    db: AsyncSession, payload: InvestigationCreate, ds: Dataset, workspace: Workspace
) -> dict[str, Any]:
    params = payload.model_dump(
        mode="json", exclude={"dataset_id", "insight_id"}, exclude_none=True
    )
    if payload.insight_id:
        insight = await db.get(Insight, payload.insight_id)
        if not insight or insight.workspace_id != workspace.id or insight.dataset_id != ds.id:
            raise HTTPException(404, "That finding no longer exists.")
        data = insight.evidence_data or {}
        if data.get("metric"):
            params |= {
                "metric": data["metric"], "grain": data["grain"],
                "time_column": data["time_column"], "period": data["period"]["start"],
            }
    return params


@router.post("/investigations", response_model=InvestigationSummary, status_code=202)
@limiter.limit("10/minute")
async def start_investigation(
    request: Request,
    payload: InvestigationCreate,
    bg: BackgroundTasks,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ds = await ready_dataset(db, payload.dataset_id, workspace)
    params = await _params(db, payload, ds, workspace)
    unfinished = (await db.execute(
        service.summaries().add_columns(Investigation.params).where(
            Investigation.workspace_id == workspace.id, Investigation.status.in_(service.UNFINISHED),
            service.not_abandoned(),
        )
    )).all()
    for same in unfinished:  # a second click follows the first one instead of repeating it
        # Without a finding, the first one may have been given its finding since.
        if (same.dataset_id, same.params) == (ds.id, params) and payload.insight_id in (None, same.insight_id):
            return _summary(same)
    if len(unfinished) >= service.MAX_OPEN:
        raise HTTPException(
            409, f"{len(unfinished)} investigations are already waiting in this workspace. Start this one when one of them is done."
        )
    # The whole question is kept in params. A title has to fit in a list, until the finding replaces it.
    subject = textwrap.shorten(payload.question or "", 200, placeholder="...") or (
        f"What changed in {params.get('metric', ds.name).replace('_', ' ')}?"
    )
    row = Investigation(
        workspace_id=workspace.id, dataset_id=ds.id, user_id=user.id,
        insight_id=payload.insight_id, title=subject, status="queued", params=params, steps=[],
    )
    db.add(row)
    audit.record(db, workspace.id, user, "investigation.started", subject, dataset=ds.name, thing=row)
    await db.commit()
    await db.refresh(row)
    after_answer(bg, db, service.run_investigation_impl, str(row.id))
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title, "status": row.status,
        "created_at": row.created_at, "started_by": user.name,
    }


@router.get("/investigations", response_model=list[InvestigationSummary])
async def list_investigations(
    dataset_id: uuid.UUID | None = None,
    limit: int = 50,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    stmt = service.summaries().where(Investigation.workspace_id == workspace.id)
    if dataset_id:
        stmt = stmt.where(Investigation.dataset_id == dataset_id)
    rows = await db.execute(stmt.order_by(Investigation.created_at.desc()).limit(max(1, min(limit, 200))))
    return [_summary(r) for r in rows.all()]


async def _owned(db: AsyncSession, investigation_id: uuid.UUID, workspace: Workspace) -> Investigation:
    row = await db.get(Investigation, investigation_id)
    if not row or row.workspace_id != workspace.id:
        raise HTTPException(404, "Investigation not found")
    return row


@router.get("/investigations/{investigation_id}", response_model=InvestigationDetail)
async def get_investigation(
    investigation_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # The page asks for this about once a second while it runs, so the dataset itself is not read.
    author = aliased(User)
    found = (await db.execute(
        select(Investigation, Dataset.name, User.name, author.name)
        .join(Dataset, Dataset.id == Investigation.dataset_id)
        .outerjoin(User, User.id == Investigation.user_id)
        .outerjoin(author, author.id == Investigation.outcome_by)
        .where(Investigation.id == investigation_id, Investigation.workspace_id == workspace.id)
    )).first()
    if not found:
        raise HTTPException(404, "Investigation not found")
    row, dataset_name, started_by, outcome_by = found
    if service.is_abandoned(row):
        row.status, row.error, row.completed_at = "failed", service.STOPPED, datetime.now(UTC)
        await db.commit()
    params = row.params or {}
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title, "status": row.status,
        "verdict": (row.result or {}).get("verdict"), "created_at": row.created_at,
        "completed_at": row.completed_at, "started_by": started_by, "dataset_name": dataset_name,
        "question": params.get("question"), "params": params, "insight_id": row.insight_id,
        "steps": row.steps or [], "result": row.result, "error": row.error,
        "outcome": _outcome(row, outcome_by), "earlier": await service.earlier(db, row),
    }


@router.put("/investigations/{investigation_id}/outcome")
async def set_outcome(
    investigation_id: uuid.UUID,
    payload: OutcomeUpdate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Outcome | None]:
    """What did it turn out to be? No text takes the answer away again."""
    row = await _owned(db, investigation_id, workspace)
    if row.status != "done":
        raise HTTPException(409, "This investigation has not finished, so there is nothing to conclude yet.")
    if await service.set_outcome(db, row, payload.text, user.id):
        # Without the text: it can name people, and the log is kept when the text is taken away.
        audit.record(
            db, workspace.id, user, "investigation.outcome" if payload.text else "investigation.outcome_removed", row.title, thing=row
        )
        await db.commit()
    by = await db.scalar(select(User.name).where(User.id == row.outcome_by)) if row.outcome_by else None
    return {"outcome": _outcome(row, by)}  # type: ignore[dict-item]


@router.delete("/investigations/{investigation_id}")
async def delete_investigation(
    investigation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row = await _owned(db, investigation_id, workspace)
    audit.record(db, workspace.id, user, "investigation.deleted", row.title, thing=row)
    await service.set_outcome(db, row, None, user.id)  # its finding is open again
    await db.delete(row)
    await db.commit()
    return {"status": "deleted"}


# ── Sharing ───────────────────────────────────────────────────────────


class ShareRequest(BaseModel):
    days: Literal[7, 30, 90] | None = 30
    include_receipts: bool = True


def _link(link: ShareLink | None) -> dict[str, Any]:
    if not link:
        return {"shared": False}
    return {
        "shared": True, "url": f"{settings.FRONTEND_URL.rstrip('/')}/s/{link.slug}", "views": link.views,
        "include_receipts": link.include_receipts,
        "expires_at": link.expires_at.isoformat() if link.expires_at else None,
    }


@router.get("/investigations/{investigation_id}/share")
async def get_share(
    investigation_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = await _owned(db, investigation_id, workspace)
    return _link(await share_service.current(db, row.id))


@router.post("/investigations/{investigation_id}/share")
async def share_investigation(
    investigation_id: uuid.UUID,
    payload: ShareRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Make a new public link. Any earlier one stops working."""
    row = await _owned(db, investigation_id, workspace)
    try:
        link = await share_service.share(
            db, row, user.id, days=payload.days, include_receipts=payload.include_receipts
        )
    except share_service.CannotShare as exc:
        raise HTTPException(409, str(exc)) from exc
    audit.record(db, workspace.id, user, "investigation.shared", row.title, days=payload.days, sql=payload.include_receipts, thing=row)
    await db.commit()
    return _link(link)


@router.delete("/investigations/{investigation_id}/share")
async def unshare_investigation(
    investigation_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = await _owned(db, investigation_id, workspace)
    if await share_service.revoke(db, row.id):
        audit.record(db, workspace.id, user, "investigation.unshared", row.title, thing=row)
        await db.commit()
    return {"shared": False}


public_router = APIRouter(tags=["investigations-public"])


@public_router.get("/s/{slug}")
@limiter.limit("60/minute")
async def read_shared(request: Request, slug: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    found = await share_service.read(db, slug)
    if not found:
        raise HTTPException(404, "This link has expired or was turned off.")
    return found
