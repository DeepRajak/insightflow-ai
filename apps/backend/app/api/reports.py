"""An investigation as a PDF."""

import contextlib
import uuid
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from sqlalchemy import Select, desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import after_answer
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace, get_workspace_to_ask
from app.middleware.rate_limit import limiter
from app.models.investigation import Investigation
from app.models.report import Report
from app.models.user import User, Workspace
from app.schemas.report import ReportCreateRequest, ReportResponse
from app.services import audit, pdf_service, storage_service
from app.workers import report_worker

router = APIRouter(prefix="/reports", tags=["reports"])

_about = Report.options["investigation_id"].as_string()


def _reports(workspace: Workspace) -> Select[Any]:
    return select(
        Report.id, Report.name, Report.status, Report.dataset_id, Report.dashboard_id, Report.pdf_path,
        Report.error, Report.created_at, Report.completed_at, _about.label("investigation_id"),
    ).where(Report.workspace_id == workspace.id)


def _shown(row: Any) -> ReportResponse:
    shown = ReportResponse.model_validate(row)
    if report_worker.is_abandoned(row):
        shown.status, shown.error = "failed", report_worker.STOPPED
    return shown


async def _read(db: AsyncSession, report_id: uuid.UUID, workspace: Workspace) -> ReportResponse:
    row = (await db.execute(_reports(workspace).where(Report.id == report_id))).first()
    if not row:
        raise HTTPException(404, "PDF not found")
    return _shown(row)


@router.post("", response_model=ReportResponse, status_code=202)
@limiter.limit("10/minute")
async def create_report(
    request: Request,
    payload: ReportCreateRequest,
    bg: BackgroundTasks,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    """A viewer may do this too: the PDF holds only what they can already read."""
    if not payload.investigation_id:
        raise HTTPException(422, "Only an investigation can be made into a PDF. Open one, and download it from there.")
    row = await db.get(Investigation, payload.investigation_id)
    if not row or row.workspace_id != workspace.id:
        raise HTTPException(404, "Investigation not found")
    try:
        dataset = await pdf_service.check_investigation(db, row)
    except pdf_service.CannotMakeReport as exc:
        raise HTTPException(409, str(exc)) from exc
    name = payload.name or row.title[:255]
    options = {"investigation_id": str(row.id), "outcome_at": row.outcome_at.isoformat() if row.outcome_at else ""}
    # A finding does not change once it is done, so its PDF is made once, and again when its outcome changes.
    same = (await db.execute(
        _reports(workspace)
        .where(
            _about == str(row.id), Report.name == name,
            func.coalesce(Report.options["outcome_at"].as_string(), "") == options["outcome_at"],
            Report.status.in_(("generating", "done")), report_worker.not_abandoned(),
        )
        .order_by(desc(Report.created_at)).limit(1)
    )).first()
    if same:
        return _shown(same)

    waiting = await db.scalar(select(func.count(Report.id)).where(
        Report.workspace_id == workspace.id, Report.status == "generating", report_worker.not_abandoned()
    ))
    if waiting and waiting >= report_worker.MAX_OPEN:
        raise HTTPException(
            409, f"{waiting} PDFs are already waiting in this workspace. Start this one when one of them is done."
        )
    report = Report(
        user_id=user.id, workspace_id=workspace.id, dataset_id=dataset.id, name=name,
        status="generating", options=options,
    )
    db.add(report)
    audit.record(db, workspace.id, user, "report.created", name)
    await db.commit()
    after_answer(bg, db, report_worker.generate_pdf_report_impl, str(report.id))
    return await _read(db, report.id, workspace)


@router.get("", response_model=list[ReportResponse])
async def list_reports(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
    limit: int = 50,
) -> list[ReportResponse]:
    rows = await db.execute(_reports(workspace).order_by(desc(Report.created_at)).limit(max(1, min(limit, 200))))
    return [_shown(r) for r in rows.all()]


@router.get("/{report_id}", response_model=ReportResponse)
async def get_report(
    report_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> ReportResponse:
    return await _read(db, report_id, workspace)


@router.get("/{report_id}/download")
async def download_report(
    report_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """A temporary link that saves the PDF under its name."""
    report = await _read(db, report_id, workspace)
    if report.status != "done" or not report.pdf_path:
        raise HTTPException(
            409, "This PDF is still being made. Try again in a moment." if report.status == "generating"
            else "This PDF could not be made. Make it again."
        )
    url = await storage_service.presigned_url(report.pdf_path, filename=pdf_service.file_name(report.name))
    audit.record(db, workspace.id, user, "report.downloaded", report.name)
    await db.commit()
    return {"url": url}


@router.delete("/{report_id}")
async def delete_report(
    report_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    report = await db.get(Report, report_id)
    if not report or report.workspace_id != workspace.id:
        raise HTTPException(404, "PDF not found")
    if report.pdf_path:
        # If the file cannot be deleted, the PDF still leaves the list.
        with contextlib.suppress(Exception):
            await storage_service.delete_object(report.pdf_path)
    await db.delete(report)
    await db.commit()
    return {"status": "deleted"}
