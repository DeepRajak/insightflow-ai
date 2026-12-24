"""Close work that a restart cut off.

Analysis, reports, investigations and document checks run inside the web process. When it
stops, nobody is left to finish them, and their rows would say "running" for ever.
"""
from __future__ import annotations

import logging
from datetime import UTC, datetime

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.investigation import Investigation
from app.models.report import Report

logger = logging.getLogger(__name__)

INTERRUPTED = "The server restarted while this was running. Try again."


async def close_interrupted(db: AsyncSession) -> int:
    """Mark everything still in progress as failed. Call once at start-up, before new work begins."""
    ended = {"status": "failed", "error": INTERRUPTED, "completed_at": datetime.now(UTC)}
    closed = 0
    for statement in (
        # The page shows ai_summary as the reason when an analysis has failed.
        update(Dataset).where(Dataset.eda_status.in_(("pending", "running")))
        .values(eda_status="failed", ai_summary=INTERRUPTED),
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
