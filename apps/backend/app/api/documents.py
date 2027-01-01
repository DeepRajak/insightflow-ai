"""Check the figures in a document against a dataset."""

import uuid
from datetime import UTC, datetime
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, Form, HTTPException, Request, UploadFile
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import after_answer, ready_dataset
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace, get_workspace_to_ask
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.user import User, Workspace
from app.services import audit
from app.services.ai import budget
from app.services.documents import reader, service

router = APIRouter(prefix="/documents", tags=["documents"])


class TextToCheck(BaseModel):
    dataset_id: uuid.UUID
    text: str = Field(min_length=1, max_length=reader.MAX_CHARS)
    title: str | None = Field(default=None, max_length=255)


def _summary(row: Any) -> dict[str, Any]:
    """From a row of `service.summaries()`."""
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title,
        "status": "failed" if service.is_abandoned(row) else row.status, "counts": row.counts,
        "created_at": row.created_at, "completed_at": row.completed_at, "started_by": row.started_by,
    }


async def _start(
    db: AsyncSession, bg: BackgroundTasks, user: User, workspace: Workspace,
    dataset_id: uuid.UUID, text: str, title: str,
) -> dict[str, Any]:
    ds = await ready_dataset(db, dataset_id, workspace)
    if not service.has_figures(text):
        raise HTTPException(422, service.NO_FIGURES)
    if not await budget.has_budget(db, workspace.id):
        raise HTTPException(429, "This workspace has used its AI questions for today. They reset at midnight UTC.")
    unfinished = (await db.execute(
        service.summaries().add_columns((DocumentCheck.body == text).label("same_text")).where(
            DocumentCheck.workspace_id == workspace.id, DocumentCheck.status.in_(service.UNFINISHED),
            service.not_abandoned(),
        )
    )).all()
    for same in unfinished:  # a second click follows the first one instead of paying for it twice
        if same.same_text and same.dataset_id == ds.id:
            return _summary(same)
    if len(unfinished) >= service.MAX_OPEN:
        raise HTTPException(
            409, f"{len(unfinished)} documents are already being checked in this workspace. Start this one when one of them is done."
        )
    row = DocumentCheck(
        workspace_id=workspace.id, dataset_id=ds.id, user_id=user.id,
        title=title[:255], status="running", body=text, result={},
    )
    db.add(row)
    audit.record(db, workspace.id, user, "document.checked", title, dataset=ds.name, thing=row)
    await db.commit()
    await db.refresh(row)
    after_answer(bg, db, service.run_impl, str(row.id))
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title, "status": row.status, "counts": None,
        "created_at": row.created_at, "completed_at": None, "started_by": user.name,
    }


@router.post("", status_code=202)
@limiter.limit("6/minute")
async def check_text(
    request: Request,
    payload: TextToCheck,
    bg: BackgroundTasks,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    text = reader.tidy(payload.text)
    return await _start(db, bg, user, workspace, payload.dataset_id, text, payload.title or service.title_for(text))


@router.post("/file", status_code=202)
@limiter.limit("6/minute")
async def check_file(
    request: Request,
    bg: BackgroundTasks,
    file: UploadFile,
    dataset_id: uuid.UUID = Form(...),  # noqa: B008
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await ready_dataset(db, dataset_id, workspace)  # first: reading a file is work, and not for a stranger's dataset
    await db.commit()  # lets go of the connection: the file may have to wait for its turn
    body = await file.read(reader.MAX_BYTES + 1)
    name = file.filename or "Document"
    try:
        text = await reader.read_in_turn(name, body)
    except reader.CannotRead as exc:
        raise HTTPException(422, str(exc)) from exc
    if len(text) > reader.MAX_CHARS:
        raise HTTPException(422, f"This has {len(text):,} characters and the limit is {reader.MAX_CHARS:,}. Paste the part you want checked.")
    return await _start(db, bg, user, workspace, dataset_id, text, name)


@router.get("")
async def list_checks(
    workspace: Workspace = Depends(get_current_workspace), db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    rows = await db.execute(
        service.summaries().where(DocumentCheck.workspace_id == workspace.id)
        .order_by(DocumentCheck.created_at.desc()).limit(50)
    )
    return [_summary(r) for r in rows.all()]


async def _owned(db: AsyncSession, check_id: uuid.UUID, workspace: Workspace) -> DocumentCheck:
    row = await db.get(DocumentCheck, check_id)
    if not row or row.workspace_id != workspace.id:
        raise HTTPException(404, "Document not found")
    return row


@router.get("/{check_id}")
async def get_check(
    check_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    # The page asks for this about once a second while it runs, so the dataset itself is not read.
    found = (await db.execute(
        select(DocumentCheck, Dataset.name, User.name)
        .join(Dataset, Dataset.id == DocumentCheck.dataset_id)
        .outerjoin(User, User.id == DocumentCheck.user_id)
        .where(DocumentCheck.id == check_id, DocumentCheck.workspace_id == workspace.id)
    )).first()
    if not found:
        raise HTTPException(404, "Document not found")
    row, dataset_name, started_by = found
    if service.is_abandoned(row):
        row.status, row.error, row.completed_at = "failed", service.STOPPED, datetime.now(UTC)
        await db.commit()
    return {
        "id": row.id, "dataset_id": row.dataset_id, "title": row.title, "status": row.status,
        "counts": (row.result or {}).get("counts"), "created_at": row.created_at,
        "completed_at": row.completed_at, "started_by": started_by, "dataset_name": dataset_name,
        "text": row.body, "result": row.result or None, "error": row.error,
    }


@router.delete("/{check_id}")
async def delete_check(
    check_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row = await _owned(db, check_id, workspace)
    audit.record(db, workspace.id, user, "document.deleted", row.title, thing=row)
    await db.delete(row)
    await db.commit()
    return {"status": "deleted"}
