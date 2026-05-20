"""Report worker — renders a PDF in the background (FastAPI BackgroundTasks).

In Profile A this would be a @celery_app.task. Here we expose the plain async
function and the API enqueues it via bg.add_task().
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime

from app.database.session import AsyncSessionLocal
from app.models.report import Report
from app.services import pdf_service

logger = logging.getLogger(__name__)


async def generate_pdf_report_impl(report_id: str) -> None:
    """Run the full PDF pipeline for a single report row."""
    rid = uuid.UUID(report_id)
    async with AsyncSessionLocal() as db:
        report = await db.get(Report, rid)
        if not report:
            logger.warning("Report worker: %s not found", report_id)
            return
        try:
            key = await pdf_service.generate_report(db, report)
            report.pdf_path = key
            report.status = "done"
            report.completed_at = datetime.now(UTC)
            await db.commit()
            logger.info("Report %s generated → %s", report_id, key)
        except Exception as exc:
            logger.exception("Report %s failed: %s", report_id, exc)
            try:
                await db.rollback()
            except Exception:
                pass
            async with AsyncSessionLocal() as fresh:
                r2 = await fresh.get(Report, rid)
                if r2:
                    r2.status = "failed"
                    r2.error = str(exc)[:1000]
                    r2.completed_at = datetime.now(UTC)
                    await fresh.commit()
