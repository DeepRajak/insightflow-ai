"""Reports API — PDF generation lifecycle."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.report import Report
from app.models.user import User, Workspace
from app.schemas.report import ReportCreateRequest, ReportResponse
from app.services import pdf_service
from app.workers.report_worker import generate_pdf_report_impl

router = APIRouter(prefix="/reports", tags=["reports"])


@router.post("", response_model=ReportResponse, status_code=202)
async def create_report(
    payload: ReportCreateRequest,
    bg: BackgroundTasks,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    """Kick off a PDF render. The worker runs in-process via BackgroundTasks (Profile B)."""

    # Validate dataset and dashboard ownership (if provided)
    if payload.dataset_id is not None:
        ds = await db.get(Dataset, payload.dataset_id)
        if not ds or ds.workspace_id != workspace.id:
            raise HTTPException(404, "Dataset not found")
    if payload.dashboard_id is not None:
        db_row = await db.get(Dashboard, payload.dashboard_id)
        if not db_row or db_row.workspace_id != workspace.id:
            raise HTTPException(404, "Dashboard not found")

    report = Report(
        user_id=user.id,
        workspace_id=workspace.id,
        dataset_id=payload.dataset_id,
        dashboard_id=payload.dashboard_id,
        name=payload.name,
        status="generating",
        options=payload.options.model_dump(),
    )
    db.add(report)
    await db.commit()
    await db.refresh(report)

    bg.add_task(generate_pdf_report_impl, str(report.id))
    return ReportResponse.model_validate(report)


@router.get("", response_model=list[ReportResponse])
async def list_reports(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
    limit: int = 50,
) -> list[ReportResponse]:
    res = await db.execute(
        select(Report)
        .where(Report.workspace_id == workspace.id)
        .order_by(desc(Report.created_at))
        .limit(min(limit, 200))
    )
    return [ReportResponse.model_validate(r) for r in res.scalars()]


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    report = await db.get(Report, report_id)
    if not report or report.workspace_id != workspace.id:
        raise HTTPException(404, "Report not found")
    return ReportResponse.model_validate(report)


@router.get("/{report_id}/download")
async def download_report(
    report_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Returns a temporary presigned URL the browser can fetch directly."""
    report = await db.get(Report, report_id)
    if not report or report.workspace_id != workspace.id:
        raise HTTPException(404, "Report not found")
    if report.status != "done" or not report.pdf_path:
        raise HTTPException(409, f"Report not ready (status={report.status})")
    url = await pdf_service.presigned_download_url(report)
    return {"url": url}


@router.delete("/{report_id}")
async def delete_report(
    report_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    report = await db.get(Report, report_id)
    if not report or report.workspace_id != workspace.id:
        raise HTTPException(404, "Report not found")
    # Best-effort delete the S3 object — if it fails, still remove the DB row.
    if report.pdf_path:
        from app.services import storage_service
        try:
            await storage_service.delete_object(report.pdf_path)
        except Exception:
            pass
    await db.delete(report)
    await db.commit()
    return {"status": "deleted"}
