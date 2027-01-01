"""Watch: compare each measure's latest full period with its own history.

No language model is involved. A scan costs nothing to run, says the same thing
every time for the same data, and reports each finding once.
"""
from __future__ import annotations

import asyncio
import hashlib
import logging
import uuid
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import and_, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.investigation import Investigation
from app.models.monitoring import DatasetSnapshot
from app.services import anomaly, metrics_service, query_service
from app.services.investigation.engine import CannotInvestigate, Investigator, Scope
from app.services.investigation.story import were, what_stopped
from app.services.profile import Measure, Profile, build_profile, format_value

logger = logging.getLogger(__name__)

WATCHED_MEASURES = 4
CONNECTED = frozenset({"postgres", "mysql", "api"})
CHANGES = ("anomaly", "trend", "segment", "recovery")  # about one period of one measure


def investigator_for(
    dataset: Dataset, profile: Profile, progress: Any = None, *, answered: dict[str, Any] | None = None
) -> Investigator:
    """Pass one `answered` dict for several measures, and what they have in common is only queried once."""
    async def run(sql: str) -> query_service.QueryResult:
        if answered is None:
            return await query_service.run_sql(dataset, sql)
        if sql not in answered:
            answered[sql] = await query_service.run_sql(dataset, sql)
        # A fresh list each time: the engine reorders what it is given.
        return replace(answered[sql], rows=list(answered[sql].rows))

    live = getattr(dataset, "source_type", None) in CONNECTED
    inv = Investigator(run, profile, progress, live=live)
    inv.loaded = getattr(dataset, "last_refreshed", None)
    return inv


def watched(profile: Profile) -> list[Measure]:
    return profile.measures[:WATCHED_MEASURES]


async def compute_pulse(dataset: Dataset, profile: Profile) -> dict[str, Any]:
    """Latest full period, the one before, and recent history for the main measures."""
    if not profile.time_columns:
        return {"metrics": [], "reason": "no_dates"}
    metrics: list[dict[str, Any]] = []
    header: dict[str, Any] = {}
    answered: dict[str, Any] = {}
    for m in watched(profile):
        inv = investigator_for(dataset, profile, answered=answered)
        try:
            scope, partial = await inv.resolve_scope(metric=m.key)
            points = (await inv.series(scope))[-27:]
        except (CannotInvestigate, query_service.QueryError) as exc:
            logger.info("No pulse for %s on %s: %s", m.key, dataset.id, exc)
            continue
        points = [p for p in points if p["period"] <= scope.current.start.isoformat()]
        by_period = {p["period"]: p["value"] for p in points}
        current = by_period.get(scope.current.start.isoformat())
        previous = by_period.get(scope.baseline.start.isoformat())
        change = (current - previous) / abs(previous) * 100 if current is not None and previous else None
        metrics.append({
            "key": m.key, "label": m.label, "format": m.format, "currency": profile.currency,
            "current": current, "previous": previous, "change_pct": change, "series": points,
            "sql": inv.evidence[-1].sql,  # of the series, which holds both figures
        })
        header = {
            "time_column": scope.time_column, "grain": scope.grain,
            "period": scope.current.as_dict(), "previous_period": scope.baseline.as_dict(),
            "partial_left_out": partial,
        }
    # With one row per order, orders and records are the same series, and only one of them has a name people use.
    named = [m["series"] for m in metrics if m["key"] != "row_count"]
    metrics = [m for m in metrics if m["key"] != "row_count" or m["series"] not in named]
    return {**header, "metrics": metrics} if metrics else {"metrics": [], "reason": "too_short"}


def detect(values: list[float]) -> dict[str, Any] | None:
    """Look at the last value of a series. Returns a finding, or None for "nothing unusual"."""
    if len(values) < anomaly.MIN_HISTORY:
        return None
    reading = anomaly.read(values)
    previous = values[-2]
    pct = (values[-1] - previous) / abs(previous) * 100 if previous else None
    before = anomaly.read(values[:-1])
    if reading and before and before.unusual() and abs(reading.step) >= 1.5 * reading.typical_step:
        normal = anomaly.read([*values[:-2], values[-1]])  # as if the odd period never happened
        if normal and normal.distance < 2:
            return {"kind": "recovery", "severity": "info", "change_pct": pct}
    if reading and reading.unusual() and (pct is None or abs(pct) >= 5):
        severity = "critical" if pct is None or abs(pct) >= 25 else "warning"
        return {"kind": "anomaly", "severity": severity, "change_pct": pct}

    recent = values[-5:]
    moves = [b - a for a, b in zip(recent, recent[1:], strict=False)]
    if recent[0] and (all(m > 0 for m in moves) or all(m < 0 for m in moves)):
        total = (recent[-1] - recent[0]) / abs(recent[0]) * 100
        if abs(total) >= 10:
            return {
                "kind": "trend", "severity": "warning" if abs(total) >= 20 else "info",
                "change_pct": total, "periods": len(moves),
            }
    return None


def _iso(moment: datetime | None) -> str | None:
    return moment.replace(tzinfo=moment.tzinfo or UTC).isoformat() if moment else None


def _fingerprint(dataset_id: uuid.UUID, *parts: str) -> str:
    return hashlib.sha256("|".join([str(dataset_id), *parts]).encode()).hexdigest()


def _sentence(finding: dict[str, Any], m: Measure, scope: Scope, head: dict[str, Any],
              path: list[dict[str, Any]], currency: str, segment: dict[str, Any] | None = None) -> str:
    pct = finding["change_pct"]
    if finding["kind"] == "segment" and segment:
        moved = "rose" if segment["current"] > segment["baseline"] else "fell"
        by = f" {abs(pct):.0f}%" if pct is not None else ""  # nothing can be a percentage of zero
        total = head["change_pct"] or 0
        return (
            f"{m.label} in {segment['segment']} {moved}{by} in {scope.current.phrase}, "
            f"from {format_value(segment['baseline'], m.format, currency)} to "
            f"{format_value(segment['current'], m.format, currency)}. "
            f"The total {f'moved {total:+.1f}%' if abs(total) >= 0.1 else 'barely moved'}, which hides it."
        )
    verb = "rose" if (pct or head["change"]) > 0 else "fell"
    size = f" {abs(pct):.1f}%" if pct is not None else ""
    if finding["kind"] == "trend":
        return (
            f"{m.label} {'have' if were(m.label) == 'were' else 'has'} {'risen' if verb == 'rose' else 'fallen'} for {finding['periods']} "
            f"{scope.grain}s in a row, {abs(pct or 0):.1f}% in total."
        )
    now = format_value(head["current"], m.format, currency)
    then = format_value(head["baseline"], m.format, currency)
    if finding["kind"] == "recovery":
        many = were(m.label) == "were"
        return f"{m.label} {'are' if many else 'is'} back to {'their' if many else 'its'} usual level at {now} in {scope.current.phrase}, after {then} the {scope.grain} before."
    text = f"{m.label} {verb}{size} in {scope.current.phrase}, from {then} to {now}."
    if path and (path[-1]["share"] or 0) > 0:
        where = " / ".join(str(p["segment"]) for p in path)
        share = path[-1]["share"]
        if share <= 100.5:
            text += f" {where} accounts for {'nearly all' if share >= 97 else f'{share:.0f}%'} of the change."
        elif m.kind == "ratio":  # an area's part in an average is not how far it moved itself
            text += f" {where} moved it by more than the whole change."
        else:
            text += f" {where} {verb} by more than the total."
    return text


# ── When a finding ends ───────────────────────────────────────────────


def ended_by_outcome() -> Any:
    """Only because someone wrote down what it turned out to be. Taking that away brings it back."""
    return select(Investigation.id).where(
        Investigation.insight_id == Insight.id, Investigation.outcome_at == Insight.retired_at
    ).exists()


def not_replaced() -> Any:
    """Nothing newer has taken its place, whatever people did with it."""
    return or_(Insight.retired_at.is_(None), ended_by_outcome())


async def retire(db: AsyncSession, ids: list[uuid.UUID]) -> None:
    """Something newer took their place, for good. The caller commits."""
    if ids:
        await db.execute(
            update(Insight).where(Insight.id.in_(ids)).values(retired_at=datetime.now(UTC))
        )


async def _retire_changes(
    db: AsyncSession, dataset: Dataset, profile: Profile, looked: dict[tuple[str, str], str],
    failed: set[str], answered: dict[str, Any],
) -> None:
    """End each change whose measure now has a newer whole period.

    `looked` holds the newest whole period of every measure and grain this scan could read. A
    measure it could not read keeps its findings: a scan that failed says nothing about them.
    """
    about = Insight.evidence_data
    rows = (await db.execute(
        select(
            Insight.id, about["metric"].as_string().label("metric"), about["grain"].as_string().label("grain"),
            about[("period", "start")].as_string().label("start"),
        ).where(Insight.dataset_id == dataset.id, Insight.kind.in_(CHANGES), not_replaced())
    )).all()
    ended = []
    for r in rows:
        if not (r.metric and r.grain and r.start) or r.metric in failed:
            continue
        about_this = (r.metric, r.grain)
        if about_this not in looked:
            # Not among the main measures any more, or they are now watched by week instead of by day.
            looked[about_this] = await _newest_period(dataset, profile, *about_this, answered) or ""
        if r.start < looked[about_this]:
            ended.append(r.id)
    await retire(db, ended)


async def _newest_period(
    dataset: Dataset, profile: Profile, metric: str, grain: str, answered: dict[str, Any]
) -> str | None:
    """Where the newest whole period starts, or None when this measure has no figure for it."""
    inv = investigator_for(dataset, profile, answered=answered)
    try:
        scope, _ = await inv.resolve_scope(metric=metric, grain=grain)  # type: ignore[arg-type]
        points = await inv.series(scope)
    except (CannotInvestigate, query_service.QueryError):
        return None
    start = scope.current.start.isoformat()
    return start if any(p["period"] == start and p["value"] is not None for p in points) else None


async def _retire_notices(db: AsyncSession, dataset: Dataset) -> None:
    """End "no new records" once there are some, and a change in the data once a load no longer has it."""
    rows = (await db.execute(
        select(Insight.id, Insight.kind, Insight.evidence_data)
        .where(Insight.dataset_id == dataset.id, Insight.kind.in_(("stale", "data_change")), not_replaced())
    )).all()
    if not rows:
        return
    last = _last_record(dataset)
    changes = await db.scalar(
        select(DatasetSnapshot.changes).where(DatasetSnapshot.dataset_id == dataset.id)
        .order_by(DatasetSnapshot.loaded_at.desc()).limit(1)
    )
    still = {c.get("text") for c in changes or []}
    ended = []
    for r in rows:
        said = r.evidence_data or {}
        if r.kind == "stale":
            over = bool(last and said.get("last_record") and said["last_record"] < last.isoformat())
        else:
            # A definition that broke is still broken at the next load, in the same words. A total that
            # moved again is news of its own, and `data_guard` has reported that already.
            over = changes is not None and not still & {c.get("text") for c in said.get("changes", [])}
        if over:
            ended.append(r.id)
    await retire(db, ended)


async def scan_dataset(db: AsyncSession, dataset: Dataset) -> list[Insight]:
    """Check the main measures and store anything new. Safe to run as often as you like."""
    metrics = await metrics_service.list_metrics(db, dataset.id)
    profile = build_profile(dataset, metrics)
    found = await _look_for_changes(db, dataset, profile) if profile.time_columns else []
    await _retire_notices(db, dataset)
    now = datetime.now(UTC)
    for i, finding in enumerate(found):
        # One moment for one scan. The Brief shows the newest first, so the main measure is the newest.
        finding.created_at = now - timedelta(microseconds=i)
    db.add_all(found)
    dataset.last_scanned_at = datetime.now(UTC)
    await db.commit()
    return found


async def _look_for_changes(db: AsyncSession, dataset: Dataset, profile: Profile) -> list[Insight]:
    found: list[Insight] = []
    seen_moves: list[tuple[str, set[tuple[str, str]]]] = []
    answered: dict[str, Any] = {}
    looked: dict[tuple[str, str], str] = {}
    failed: set[str] = set()
    for m in watched(profile):
        inv = investigator_for(dataset, profile, answered=answered)
        try:
            scope, _ = await inv.resolve_scope(metric=m.key)
            points = await inv.series(scope)
            history = inv.evidence[-1]
            points = [
                p for p in points
                if p["value"] is not None and p["period"] <= scope.current.start.isoformat()
            ]
            if not points or points[-1]["period"] != scope.current.start.isoformat():
                continue
            finding = detect([inv.even(scope, p["period"], float(p["value"])) for p in points])
            # The total can look ordinary while one segment has collapsed inside it.
            head = await inv.headline(scope)
            if finding:  # found in months made equally long, and told in the amounts people know
                back = finding.get("periods", 1)
                then, now = float(points[-1 - back]["value"]), float(points[-1]["value"])
                finding["change_pct"] = (now - then) / abs(then) * 100 if then else None
            path: list[dict[str, Any]] = []
            place: dict[str, Any] | None = None
            searched: dict[str, Any] | None = None
            if (not finding and m is profile.measures[0]) or (finding and finding["kind"] == "anomaly"):
                where = await inv.locate(scope, head["change"], points)  # the same way as an investigation, so they agree
                path, place, searched = where["path"], where["place"], where["searched"]
            segment = place if not finding else None
            if segment:
                finding = {"kind": "segment", "severity": "warning", "change_pct": segment["change_pct"]}
            looked[m.key, scope.grain] = scope.current.start.isoformat()
            if not finding:
                continue
            fingerprint = _fingerprint(dataset.id, finding["kind"], m.key, scope.current.start.isoformat())
            known = await db.scalar(select(Insight.id).where(Insight.fingerprint == fingerprint).limit(1))
        except (CannotInvestigate, query_service.QueryError) as exc:
            logger.info("Skipped %s on %s: %s", m.key, dataset.id, exc)
            failed.add(m.key)
            continue

        # Revenue, quantity and row count usually move together. Report the first.
        places = {(p["dimension"], str(p["segment"])) for p in path}
        if any(d == head["direction"] and (places & seen or places == seen) for d, seen in seen_moves):
            continue
        seen_moves.append((head["direction"], places))
        if known:
            continue
        # The query that gives the figures in the sentence. Only two of the kinds compare two totals.
        source = {"trend": history.id, "segment": segment and segment["evidence"]}.get(finding["kind"], head["evidence"])
        found.append(Insight(
            dataset_id=dataset.id,
            workspace_id=dataset.workspace_id,
            kind=finding["kind"],
            severity=finding["severity"],
            narrative=" ".join(filter(None, [
                _sentence(finding, m, scope, head, path, profile.currency, segment), what_stopped(searched, scope.current.phrase),
            ])),
            evidence_sql=next(e.sql for e in inv.evidence if e.id == source),
            evidence_data={
                "metric": m.key, "metric_label": m.label, "format": m.format,
                "currency": profile.currency, "grain": scope.grain, "time_column": scope.time_column,
                "period": scope.current.as_dict(), "baseline_period": scope.baseline.as_dict(),
                "current": head["current"], "baseline": head["baseline"],
                "change_pct": finding["change_pct"], "path": path, "series": points[-26:],
                "data_loaded_at": _iso(dataset.last_refreshed),
            },
            suggested_action="investigate",
            delivered_via=["in_app"],
            fingerprint=fingerprint,
        ))
    await _retire_changes(db, dataset, profile, looked, failed, answered)

    stale = _stale_source(dataset)
    if stale:
        known = await db.scalar(select(Insight.id).where(Insight.fingerprint == stale.fingerprint).limit(1))
        if not known:
            found.append(stale)
    return found


def _last_record(dataset: Dataset) -> date | None:
    """The date of the newest record, when that can be known."""
    limit = (dataset.cleaning_report or {}).get("row_limit")
    if limit and not limit.get("newest_first"):
        return None  # we hold an arbitrary part of the table, so its last date says nothing
    main = (dataset.pulse or {}).get("time_column")
    column = next((c for c in (dataset.eda_report or {}).get("columns", []) if main and c["name"] == main), None)
    return date.fromisoformat(str(column["date_max"])[:10]) if column and column.get("date_max") else None


def _stale_source(dataset: Dataset, today: date | None = None) -> Insight | None:
    """A connected source that stopped producing records looks like a quiet week. Say so."""
    pulse = dataset.pulse or {}
    last = _last_record(dataset)
    if dataset.source_type not in CONNECTED or not last:
        return None
    quiet = ((today or datetime.now(UTC).date()) - last).days
    allowed = {"day": 3, "week": 10, "month": 40}[pulse["grain"]]
    if quiet <= allowed:
        return None
    return Insight(
        dataset_id=dataset.id, workspace_id=dataset.workspace_id, kind="stale", severity="warning",
        narrative=f"No new records since {last:%d %b %Y}, {quiet} days ago. Check that the source is still updating.",
        evidence_sql=f'SELECT MAX("{pulse["time_column"]}") AS latest FROM data',
        evidence_data={"last_record": last.isoformat(), "days": quiet},
        delivered_via=["in_app"],
        fingerprint=_fingerprint(dataset.id, "stale", last.isoformat()),
    )


# Hourly, daily and weekly jobs come due at the same minute, and the server can carry one.
_one_job = asyncio.Lock()


async def run_for_cadence(cadence: str, *, max_workspace_per_run: int = 10) -> dict[str, int]:
    """Refresh connected sources that are due, then scan every dataset on this cadence that has new data."""
    async with _one_job:
        return await _run_for_cadence(cadence, max_workspace_per_run)


async def _run_for_cadence(cadence: str, max_workspace_per_run: int) -> dict[str, int]:
    from app.database.session import AsyncSessionLocal

    counts = {"datasets_scanned": 0, "insights_created": 0, "failed": 0}
    async with AsyncSessionLocal() as db:
        rows = await db.execute(
            select(Dataset.id, Dataset.workspace_id).where(
                Dataset.refresh_cadence == cadence,
                or_(
                    # A source that failed is tried again, so one bad night does not end the schedule.
                    and_(Dataset.source_type.in_(CONNECTED), Dataset.eda_status.in_(("done", "failed"))),
                    # A file only changes when someone uploads another, and it is scanned then.
                    and_(
                        Dataset.eda_status == "done",
                        or_(Dataset.last_scanned_at.is_(None), Dataset.last_scanned_at < Dataset.last_refreshed),
                    ),
                ),
            ).order_by(Dataset.last_scanned_at.nulls_first(), Dataset.created_at)
        )
        due = list(rows.all())

    per_workspace: dict[uuid.UUID, int] = {}
    for dataset_id, workspace_id in due:
        if per_workspace.get(workspace_id, 0) >= max_workspace_per_run:
            continue
        per_workspace[workspace_id] = per_workspace.get(workspace_id, 0) + 1
        # One session each, so a source that is down cannot spoil the rest.
        async with AsyncSessionLocal() as db:
            found = await _check_one(db, dataset_id)
        if found is None:
            counts["failed"] += 1
        else:
            counts["insights_created"] += found
            counts["datasets_scanned"] += 1
    return counts


async def _check_one(db: AsyncSession, dataset_id: uuid.UUID) -> int | None:
    """How many findings are new, or None when the check failed."""
    from app.services import pipeline  # imports this module

    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.eda_status not in ("done", "failed"):
        return 0  # deleted, or being loaded by someone right now
    connected, had_failed = ds.source_type in CONNECTED, ds.eda_status == "failed"
    try:
        # Written first: if this one brings the server down, the next run starts with another.
        ds.last_scanned_at = datetime.now(UTC)
        await db.commit()
        if connected:
            await pipeline.refresh_dataset(db, ds, introduce=had_failed)
        found = await scan_dataset(db, ds)
        if had_failed:
            # Only if it still says so: someone may have started a load of their own meanwhile.
            await db.execute(
                update(Dataset).where(Dataset.id == dataset_id, Dataset.eda_status == "failed").values(eda_status="done")
            )
            await db.commit()
        return len(found)
    except pipeline.Superseded:
        return 0
    except Exception as exc:
        logger.exception("Scheduled check failed for dataset %s", dataset_id)
        await db.rollback()
        if connected:
            await db.execute(update(Dataset).where(Dataset.id == dataset_id).values(
                source_error=str(exc) if isinstance(exc, query_service.DataUnavailable)
                else "The last scheduled check did not finish."
            ))
            await db.commit()
        return None
