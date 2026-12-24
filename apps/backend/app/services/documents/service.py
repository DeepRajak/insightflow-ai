"""Run document checks in the background and keep their progress where the page can see it."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import Select, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.user import User
from app.services.ai.service import dataset_context
from app.services.documents import checker
from app.services.evidence import extract_claims
from app.services.query_service import DataUnavailable
from app.utils.lane import Lane

logger = logging.getLogger(__name__)

UNFINISHED = ("queued", "running")
MAX_OPEN = 3  # one check can take a minute or two, so a longer queue would not be worth waiting in
LANE = Lane(seconds=8 * 60)
_ABANDONED_AFTER = timedelta(minutes=10)
STOPPED = "This stopped part way, probably because the server restarted. Run it again."
NO_FIGURES = "There are no figures to check in this text. Dates and whole numbers up to 12 are read as wording."


def title_for(text: str) -> str:
    first = next((line.strip() for line in text.splitlines() if line.strip()), "Pasted text")
    return first if len(first) <= 80 else f"{first[:77].rsplit(' ', 1)[0]}..."


def has_figures(text: str) -> bool:
    return bool(extract_claims(text))


def summaries() -> Select[Any]:
    """What a list shows. The text and the verdict on each figure stay in the database."""
    return select(
        DocumentCheck.id, DocumentCheck.dataset_id, DocumentCheck.title, DocumentCheck.status,
        DocumentCheck.result["counts"].label("counts"),
        DocumentCheck.created_at, DocumentCheck.completed_at, User.name.label("started_by"),
    ).outerjoin(User, User.id == DocumentCheck.user_id)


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
        DocumentCheck.status.not_in(UNFINISHED),
        DocumentCheck.created_at >= datetime.now(UTC) - _ABANDONED_AFTER,
        DocumentCheck.id.in_(list(LANE.jobs)),
    )


async def run(db: AsyncSession, row: DocumentCheck) -> None:
    """Check one text, when its turn comes.

    Raises checker.CheckerUnavailable when no model answers, and DataUnavailable when the rows cannot be read.
    """
    try:
        async with LANE.turn(row.id):
            await _work(db, row)
    except TimeoutError as exc:
        await db.rollback()
        raise checker.CheckerUnavailable from exc


async def _work(db: AsyncSession, row: DocumentCheck) -> None:
    dataset = await db.get(Dataset, row.dataset_id)
    if not dataset:
        raise checker.CheckerUnavailable
    context = await dataset_context(db, dataset)

    async def progress(figures: list[dict[str, Any]], total: int) -> None:
        # A new object each time, so the session notices the change.
        row.result = {"figures": [dict(f) for f in figures], "left_out": 0, "counts": checker.count(figures)}
        await db.commit()

    result = await checker.check(dataset, context, row.body, progress)
    row.result = {
        **result,
        "data_loaded_at": dataset.last_refreshed.isoformat() if dataset.last_refreshed else None,
    }
    row.status, row.completed_at = "done", datetime.now(UTC)
    await db.commit()


async def run_impl(check_id: str) -> None:
    """Background entry point. Never raises: failures are stored on the row."""
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        row = await db.get(DocumentCheck, uuid.UUID(check_id))
        if not row:
            return
        await db.commit()  # hands the connection back while this waits for its turn
        try:
            await run(db, row)
        except Exception as exc:
            await db.rollback()
            async with AsyncSessionLocal() as fresh:
                failed = await fresh.get(DocumentCheck, uuid.UUID(check_id))
                if not failed:
                    return  # someone deleted it while it ran, which is how it is cancelled
                failed.status = "failed"
                if isinstance(exc, checker.CheckerUnavailable):
                    failed.error = (
                        "The AI provider is not answering, and it is needed to work out what each figure "
                        "refers to. Try again in a minute."
                    )
                elif isinstance(exc, DataUnavailable):
                    failed.error = str(exc)[:500]
                else:
                    logger.error("Document check %s failed", check_id, exc_info=exc)
                    failed.error = "Something went wrong on our side. Try again."
                failed.completed_at = datetime.now(UTC)
                await fresh.commit()
