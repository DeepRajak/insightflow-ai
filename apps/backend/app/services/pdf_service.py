"""PDF report generation — WeasyPrint + Jinja2.

Pipeline:
  1. Load context (dataset + KPIs + recent insights + preview rows)
  2. Optionally compose a fresh executive summary via Gemini
  3. Render the report.html Jinja template
  4. Convert HTML → PDF via WeasyPrint
  5. Upload bytes to R2/S3 via storage_service
  6. Return the storage key (caller can generate presigned URL)

WeasyPrint native deps (libcairo, pango, gdk-pixbuf, libffi) must be installed in
the runtime image. They're already in apps/backend/Dockerfile for Profile B.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime
from pathlib import Path
from typing import Any

from jinja2 import Environment, FileSystemLoader, select_autoescape
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.report import Report
from app.models.user import User
from app.services import etl_service, storage_service

logger = logging.getLogger(__name__)

TEMPLATES_DIR = Path(__file__).resolve().parents[1] / "templates"

_env = Environment(
    loader=FileSystemLoader(str(TEMPLATES_DIR)),
    autoescape=select_autoescape(["html"]),
)


async def _build_context(db: AsyncSession, report: Report) -> dict[str, Any]:
    """Gather everything the template needs."""
    user = await db.get(User, report.user_id)
    dataset = await db.get(Dataset, report.dataset_id) if report.dataset_id else None

    ctx: dict[str, Any] = {
        "report": report,
        "options": report.options or {},
        "generated_at": datetime.now(UTC).strftime("%d %B %Y · %H:%M UTC"),
        "user_name": user.name if user else "InsightFlow user",
        "dataset_name": dataset.name if dataset else "this workspace",
        "dataset_source": dataset.source_type if dataset else "—",
        "row_count": dataset.row_count if dataset and dataset.row_count is not None else "—",
        "col_count": dataset.col_count if dataset and dataset.col_count is not None else "—",
        "summary": dataset.ai_summary if dataset else None,
        "kpis": dataset.kpis if dataset else [],
        "insights": [],
        "preview_columns": [],
        "preview_rows": [],
    }

    # Recent insights for the workspace, prefer those for this dataset
    insight_stmt = (
        select(Insight)
        .where(Insight.workspace_id == report.workspace_id, Insight.dismissed_at.is_(None))
        .order_by(desc(Insight.created_at))
        .limit(10)
    )
    if dataset:
        insight_stmt = insight_stmt.where(Insight.dataset_id == dataset.id)
    insight_res = await db.execute(insight_stmt)
    ctx["insights"] = [
        {
            "severity": i.severity,
            "kind": i.kind,
            "narrative": i.narrative,
            "created_at_display": i.created_at.strftime("%d %b %Y"),
        }
        for i in insight_res.scalars()
    ]

    # Data preview (first 20 rows)
    if dataset:
        try:
            df = await etl_service.load_universal(dataset)
            head = df.head(20)
            ctx["preview_columns"] = head.columns
            # Coerce values to JSON-safe / displayable strings
            ctx["preview_rows"] = [
                [etl_service._json_safe(v) for v in row.values()]
                for row in head.to_dicts()
            ]
        except Exception as exc:
            logger.warning("PDF: preview unavailable for dataset %s: %s", dataset.id, exc)

    return ctx


async def generate_report(db: AsyncSession, report: Report) -> str:
    """Render the report to PDF, upload to storage, return the storage key."""
    # Avoid importing weasyprint at module level — it touches libpango / libcairo
    # at import time, which crashes on dev machines without those libs installed.
    from weasyprint import HTML  # type: ignore

    ctx = await _build_context(db, report)
    template = _env.get_template("report.html")
    html_str = template.render(**ctx)

    # Render to PDF bytes
    pdf_bytes = HTML(string=html_str).write_pdf()

    # Upload to R2/S3
    safe_name = "".join(c if c.isalnum() or c in "-_." else "_" for c in report.name)
    filename = f"{safe_name}-{uuid.uuid4().hex[:8]}.pdf"
    key = await storage_service.upload_bytes(
        body=pdf_bytes,
        filename=filename,
        workspace_id=report.workspace_id,
        prefix="reports",
        content_type="application/pdf",
    )
    return key


async def presigned_download_url(report: Report, expires_in: int = 3600) -> str | None:
    """Return a temporary download URL for a completed report."""
    if not report.pdf_path:
        return None
    return await storage_service.presigned_url(report.pdf_path, expires_in=expires_in)
