"""Makes a PDF in the background, one at a time."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import or_, update

from app.database.session import AsyncSessionLocal
from app.models.report import Report
from app.services import pdf_service, storage_service
from app.utils.lane import Lane

logger = logging.getLogger(__name__)

MAX_OPEN = 5  # waiting or being made in one workspace
LANE = Lane(seconds=4 * 60)
# Work runs inside the web process. If that restarts, nobody is left to finish it.
_ABANDONED_AFTER = timedelta(minutes=10)
STOPPED = "This stopped part way, probably because the server restarted. Make it again."
_FAILED = "The PDF could not be made. Try again."


def is_abandoned(row: Any) -> bool:
    """Says it is being made, and nobody is working on it."""
    created = row.created_at if row.created_at.tzinfo else row.created_at.replace(tzinfo=UTC)
    return (
        row.status == "generating" and row.id not in LANE.jobs
        and datetime.now(UTC) - created > _ABANDONED_AFTER
    )


def not_abandoned() -> Any:
    """The same rule, for a query."""
    return or_(
        Report.status != "generating",
        Report.created_at >= datetime.now(UTC) - _ABANDONED_AFTER,
        Report.id.in_(list(LANE.jobs)),
    )


async def generate_pdf_report_impl(report_id: str) -> None:
    """Background entry point. Never raises: failures are stored on the row."""
    rid = uuid.UUID(report_id)
    key = None
    try:
        async with LANE.turn(rid), AsyncSessionLocal() as db:
            report = await db.get(Report, rid)
            if not report:
                return  # deleted while it waited
            key = await pdf_service.generate_report(db, report)
        ended = {"status": "done", "pdf_path": key, "error": None}
    except Exception as exc:
        logger.error("Report %s failed", report_id, exc_info=exc)
        safe = isinstance(exc, pdf_service.CannotMakeReport)
        ended = {"status": "failed", "error": str(exc) if safe else _FAILED}
    async with AsyncSessionLocal() as db:
        kept = await db.execute(update(Report).where(Report.id == rid).values(**ended, completed_at=datetime.now(UTC)))
        await db.commit()
    if key and not kept.rowcount:
        await storage_service.delete_object(key)  # deleted while it was being made
