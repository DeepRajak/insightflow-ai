"""Run investigations and keep their progress where the page can see it."""
from __future__ import annotations

import contextlib
import logging
import uuid
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import Select, or_, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.investigation import Investigation
from app.models.user import User
from app.services import data_guard, metrics_service, privacy, query_service
from app.services.ai import budget
from app.services.ai.base import LLMRequest
from app.services.ai.router import complete_with_failover
from app.services.ai.service import dataset_context
from app.services.insights_service import CHANGES, investigator_for
from app.services.investigation import story as story_writer
from app.services.investigation.engine import CannotInvestigate, Scope, checks_that_can_lower
from app.services.profile import Profile, build_profile
from app.utils.lane import Lane

logger = logging.getLogger(__name__)

UNFINISHED = ("queued", "running")
MAX_OPEN = 5  # waiting or running in one workspace, so nobody has to wait behind a pile
LANE = Lane(seconds=8 * 60)
# Work runs inside the web process. If that restarts, nobody is left to finish it.
_ABANDONED_AFTER = timedelta(minutes=10)
STOPPED = "This stopped part way, probably because the server restarted. Run it again."
_TOO_LONG = "This took too long and was stopped. Try a longer period, such as weeks instead of days."


def summaries() -> Select[Any]:
    """What a list shows. A finished write-up is about 28 KB, so it stays in the database."""
    return select(
        Investigation.id, Investigation.dataset_id, Investigation.insight_id, Investigation.title,
        Investigation.status, Investigation.result["verdict"].as_string().label("verdict"),
        Investigation.created_at, Investigation.completed_at, Investigation.outcome, User.name.label("started_by"),
    ).outerjoin(User, User.id == Investigation.user_id)


def is_abandoned(row: Any) -> bool:
    """Says it is running, and nobody is working on it. Takes a row of either kind."""
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
    return (
        row.status in UNFINISHED and row.id not in LANE.jobs
        and datetime.now(UTC) - created > _ABANDONED_AFTER
    )


def not_abandoned() -> Any:
    """The same rule, for a query."""
    return or_(
        Investigation.status.not_in(UNFINISHED),
        Investigation.created_at >= datetime.now(UTC) - _ABANDONED_AFTER,
        Investigation.id.in_(list(LANE.jobs)),
    )


async def options(db: AsyncSession, dataset: Dataset) -> dict[str, Any]:
    """What can be investigated on this dataset, for the form that starts one."""
    profile = build_profile(dataset, await metrics_service.list_metrics(db, dataset.id))
    out: dict[str, Any] = {
        "measures": [{"key": m.key, "label": m.label} for m in profile.measures],
        "time_columns": profile.time_columns,
        "dimensions": profile.dimensions,
        "available": False,
    }
    inv = investigator_for(dataset, profile)
    try:
        scope, partial = await inv.resolve_scope()
    except (CannotInvestigate, query_service.QueryError) as exc:
        return {**out, "reason": str(exc)}
    return {
        **out, "available": True, "grain": scope.grain, "partial_left_out": partial,
        "period": scope.current.as_dict(), "previous_period": scope.baseline.as_dict(),
    }


async def _scope_from_question(question: str, profile: Profile, context: str) -> dict[str, Any]:
    """Let the model choose what the question is about, from options we already know work."""
    schema = {
        "type": "object",
        "additionalProperties": False,
        "properties": {
            "metric": {"type": "string", "enum": [m.key for m in profile.measures]},
            "grain": {"type": "string", "enum": ["auto", "day", "week", "month"]},
            "period": {"type": "string"},
            "compare_to": {"type": "string", "enum": ["previous", "year_ago"]},
        },
        "required": ["metric", "grain", "period", "compare_to"],
    }
    resp = await complete_with_failover(
        LLMRequest(
            system_prompt=(
                "Work out what change a question is about. metric: the closest measure. "
                "grain: the length of the period asked about, or auto if the question does not say. "
                "period: any date inside that period as YYYY-MM-DD, or an empty string for the latest. "
                "Relative dates count from the latest date in the data. compare_to: year_ago only "
                "when the question asks about last year."
            ),
            cacheable_prefix=context,
            user_prompt=question,
            response_schema=schema,
            max_tokens=300,
        ),
        kind="investigation_scope",
    )
    picked = resp.parsed or {}
    scope: dict[str, Any] = {"metric": picked.get("metric"), "compare_to": picked.get("compare_to", "previous")}
    if picked.get("grain") in ("day", "week", "month"):
        scope["grain"] = picked["grain"]
    with contextlib.suppress(ValueError):
        scope["period"] = date.fromisoformat(picked.get("period") or "")
    return scope


async def _open_finding(db: AsyncSession, dataset: Dataset, scope: Scope) -> uuid.UUID | None:
    """The finding about this very change, if nobody has looked into it yet.

    Known only now: the form, a question and another assistant can all leave the period open.
    """
    if scope.compare_to != "previous":
        return None  # a finding compares with the period before, so this answers something else
    about = Insight.evidence_data
    looked_into = select(Investigation.id).where(
        Investigation.insight_id == Insight.id, Investigation.status != "failed", not_abandoned()
    ).exists()
    return await db.scalar(
        select(Insight.id).where(
            Insight.dataset_id == dataset.id, Insight.kind.in_(CHANGES),
            Insight.retired_at.is_(None), Insight.dismissed_at.is_(None),
            about["metric"].as_string() == scope.measure.key, about["grain"].as_string() == scope.grain,
            about["time_column"].as_string() == scope.time_column,
            about[("period", "start")].as_string() == scope.current.start.isoformat(),
            ~looked_into,
        ).order_by(Insight.created_at.desc()).limit(1)
    )


# ── What it turned out to be ──────────────────────────────────────────


async def set_outcome(db: AsyncSession, row: Investigation, text: str | None, user_id: uuid.UUID) -> bool:
    """Write it down, or take it away with None. Says whether that changed anything. The caller commits.

    The finding it came from ends with it, and comes back without it. `retired_at` is then the time of
    the outcome, so a finding that something newer replaced is told apart and stays away.
    """
    if text == row.outcome:
        return False
    before, now = row.outcome_at, datetime.now(UTC)
    row.outcome, row.outcome_by, row.outcome_at = (text, user_id, now) if text else (None, None, None)
    if row.insight_id:
        ends = row.outcome_at or await db.scalar(  # another one of the same finding may have an outcome too
            select(Investigation.outcome_at).where(
                Investigation.insight_id == row.insight_id, Investigation.id != row.id,
                Investigation.outcome_at.is_not(None),
            ).order_by(Investigation.outcome_at.desc()).limit(1)
        )
        await db.execute(
            update(Insight)
            .where(Insight.id == row.insight_id, or_(Insight.retired_at.is_(None), Insight.retired_at == before))
            .values(retired_at=ends)
        )
    return True


async def earlier(db: AsyncSession, row: Investigation, limit: int = 3) -> list[dict[str, str]]:
    """What the same measure in the same place turned out to be before, the newest period first."""
    result = row.result or {}
    if row.status != "done" or not result.get("path"):
        return []

    def place(path: list[dict[str, Any]] | None) -> tuple[str, str] | None:
        return (path[-1]["dimension"], str(path[-1]["segment"])) if path else None

    scope, about = result["scope"], Investigation.result
    start = about[("scope", "current", "start")].as_string()
    rows = (await db.execute(
        select(
            Investigation.id, Investigation.title, Investigation.outcome, Investigation.created_at,
            start.label("start"), about[("scope", "current")].label("period"), about["path"].label("path"),
        ).where(
            Investigation.dataset_id == row.dataset_id, Investigation.id != row.id,
            Investigation.status == "done", Investigation.outcome.is_not(None),
            about[("scope", "metric")].as_string() == scope["metric"], start <= scope["current"]["start"],
        ).order_by(start.desc(), Investigation.created_at.desc())
    )).all()
    return [
        {
            "id": str(r.id), "title": r.title, "outcome": r.outcome,
            "period": r.period.get("phrase") or r.period["label"],
        }
        for r in rows
        # The same period again counts when it was looked into before this.
        if place(r.path) == place(result["path"])
        and (r.start < scope["current"]["start"] or r.created_at < row.created_at)
    ][:limit]


async def run_investigation(db: AsyncSession, row: Investigation) -> None:
    """Work one investigation through to a finding, when its turn comes. Raises CannotInvestigate."""
    try:
        async with LANE.turn(row.id):
            row.status = "running"
            await db.commit()
            await _work(db, row)
    except TimeoutError as exc:
        await db.rollback()
        raise CannotInvestigate(_TOO_LONG) from exc


async def _work(db: AsyncSession, row: Investigation) -> None:
    dataset = await db.get(Dataset, row.dataset_id)
    if not dataset:
        raise CannotInvestigate("The dataset no longer exists.")

    async def progress(key: str, text: str) -> None:
        row.steps = [*row.steps, {"key": key, "text": text, "at": datetime.now(UTC).isoformat()}]
        await db.commit()

    profile = build_profile(dataset, await metrics_service.list_metrics(db, dataset.id))
    params = dict(row.params or {})
    question = params.get("question")
    use_ai = await budget.has_budget(db, row.workspace_id)
    context = await dataset_context(db, dataset) if use_ai else ""

    wanted: dict[str, Any] = {
        k: params[k] for k in ("metric", "time_column", "grain", "compare_to") if params.get(k)
    }
    if params.get("period"):
        wanted["period"] = date.fromisoformat(params["period"])
    if question and use_ai and not wanted.get("metric"):
        await progress("scope", "Working out what the question is about")
        try:
            wanted = {**await _scope_from_question(question, profile, context), **wanted}
        except Exception as exc:
            logger.warning("Could not read a scope from the question, using defaults: %s", exc)

    inv = investigator_for(dataset, profile, progress)
    scope, partial = await inv.resolve_scope(**wanted)
    if not row.insight_id:
        row.insight_id = await _open_finding(db, dataset, scope)
    loaded = dataset.last_refreshed  # the first query may have opened a newer load
    result = await inv.investigate(scope, partial)
    guard = data_guard.as_investigation_check(await data_guard.latest(db, dataset.id), scope.measure.key)
    if guard:
        result["checks"].append(guard)
        result["checks_that_can_lower"] = checks_that_can_lower(result["checks"])
        if guard["status"] == "warn" and result["verdict"] == "solid":
            result["verdict"] = "caution"

    if use_ai and result["headline"]["change"]:
        await progress("followup", "Asking what else is worth checking")
        try:
            queries = await story_writer.propose_followups(result, context, question)
        except Exception as exc:
            logger.warning("No further queries: %s", exc)
            queries = []
        for i, q in enumerate(queries):
            try:
                res = await query_service.run_untrusted_sql(dataset, q["sql"], max_rows=12)
            except query_service.QueryError as exc:
                logger.info("Further query dropped: %s", str(exc)[:200])
                continue
            # Evidence is read by the model and can be shared, so it holds nothing private.
            safe = await privacy.for_model(dataset, q["sql"], res)
            if res.rows and safe.rows is not None and not safe.real:
                result["evidence"].append({
                    "id": f"F{i + 1}", "title": q["question"], "sql": q["sql"],
                    "columns": res.columns, "rows": res.rows, "followup": True,
                })

    # None when a newer load took over half way: then no single date is right.
    result["data_loaded_at"] = (
        loaded.replace(tzinfo=loaded.tzinfo or UTC).isoformat()
        if loaded and dataset.last_refreshed == loaded else None
    )
    await progress("write", "Writing it up and checking every figure")
    result["story"] = (
        await story_writer.write_story(result, question) if use_ai else story_writer.plain_story(result)
    )
    row.result = result
    row.title = result["story"]["headline"]
    row.status = "done"
    row.completed_at = datetime.now(UTC)
    await db.commit()


async def run_investigation_impl(investigation_id: str) -> None:
    """Background entry point. Never raises: failures are stored on the row."""
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        row = await db.get(Investigation, uuid.UUID(investigation_id))
        if not row:
            return
        await db.commit()  # hands the connection back while this waits for its turn
        try:
            await run_investigation(db, row)
        except Exception as exc:
            await db.rollback()
            async with AsyncSessionLocal() as fresh:
                failed = await fresh.get(Investigation, uuid.UUID(investigation_id))
                if not failed:
                    return  # someone deleted it while it ran, which is how it is cancelled
                known = isinstance(exc, (CannotInvestigate, query_service.QueryError))
                if not known:
                    logger.error("Investigation %s failed", investigation_id, exc_info=exc)
                failed.status = "failed"
                failed.error = str(exc)[:500] if known else "Something went wrong on our side. Try again."
                failed.completed_at = datetime.now(UTC)
                await fresh.commit()
