"""Close work that a restart cut off.

Analysis, reports, investigations and document checks run inside the web process. When it
stops, nobody is left to finish them, and their rows would say "running" for ever.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import load_only

from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.investigation import Investigation
from app.models.monitoring import DatasetSnapshot
from app.models.report import Report
from app.services.insights_service import CONNECTED

logger = logging.getLogger(__name__)

INTERRUPTED = "The server restarted while this was running. Try again."


async def load_failed(db: AsyncSession, ds: Dataset, reason: str) -> None:
    """Close a load that did not finish. What the one before left is still good, so it opens again. The caller commits."""
    if await _whole(db, ds) and not _privacy_waits(ds):
        ds.eda_status, ds.source_error = "done", reason
        return
    ds.eda_status, ds.ai_summary = "failed", reason  # the page shows the summary as the reason
    if ds.source_type in CONNECTED:
        ds.source_error = reason


async def _whole(db: AsyncSession, ds: Dataset) -> bool:
    """Whether the saved rows and the stored figures come from the same load.

    The rows are saved first, and the figures together with a snapshot of that load. A load that stopped
    between the two leaves new rows beside old figures.
    """
    return bool(ds.clean_path and await db.scalar(
        select(DatasetSnapshot.id)
        .where(DatasetSnapshot.dataset_id == ds.id, DatasetSnapshot.loaded_at == ds.last_refreshed).limit(1)
    ))


def _privacy_waits(ds: Dataset) -> bool:
    """Someone hid or showed a column after the last load, so what is stored may still quote its values."""
    if not ds.last_refreshed:
        return True
    loaded = ds.last_refreshed if ds.last_refreshed.tzinfo else ds.last_refreshed.replace(tzinfo=UTC)
    changed = [mark["changed_at"] for mark in (ds.sensitive_columns or {}).values() if mark.get("changed_at")]
    return any(datetime.fromisoformat(moment) > loaded for moment in changed)


async def close_interrupted(db: AsyncSession) -> int:
    """End everything still in progress. Call once at start-up, before new work begins."""
    ended = {"status": "failed", "error": INTERRUPTED, "completed_at": datetime.now(UTC)}
    loads = (await db.scalars(
        select(Dataset).where(Dataset.eda_status.in_(("pending", "running"))).options(load_only(
            Dataset.clean_path, Dataset.last_refreshed, Dataset.sensitive_columns, Dataset.source_type, raiseload=True,
        ))
    )).all()
    for ds in loads:
        await load_failed(db, ds, INTERRUPTED)
    await db.flush()
    closed = len(loads)
    for statement in (
        update(Report).where(Report.status == "generating").values(**ended),
        update(Investigation).where(Investigation.status.in_(("queued", "running"))).values(**ended),
        update(DocumentCheck).where(DocumentCheck.status.in_(("queued", "running"))).values(**ended),
    ):
        result = await db.execute(statement.execution_options(synchronize_session=False))
        closed += result.rowcount or 0
    await db.commit()
    if closed:
        logger.warning("Closed %s jobs that a restart cut off", closed)
    return closed
