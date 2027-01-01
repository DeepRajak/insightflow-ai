"""Findings: what the scan noticed."""

import logging
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import after_answer, in_utc, ready_dataset
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.user import User, Workspace
from app.schemas.insight import InsightResponse
from app.services.brief_service import active_insights, linked_investigations
from app.utils.scan_lock import one_scan

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/insights", tags=["insights"])


class SnoozeRequest(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


@router.get("", response_model=list[InsightResponse])
async def list_insights(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
    limit: int = 100,
    dataset_id: uuid.UUID | None = None,
    include_dismissed: bool = False,
    since: datetime | None = None,
) -> list[InsightResponse]:
    stmt = select(Insight).where(Insight.workspace_id == workspace.id)
    if dataset_id:
        stmt = stmt.where(Insight.dataset_id == dataset_id)
    if not include_dismissed:
        stmt = stmt.where(active_insights())
    if since:
        stmt = stmt.where(Insight.created_at > in_utc(since))
    stmt = stmt.order_by(desc(Insight.created_at)).limit(max(1, min(limit, 500)))
    found = list((await db.execute(stmt)).scalars())
    linked = await linked_investigations(db, [i.id for i in found])
    out = []
    for i in found:
        item = InsightResponse.model_validate(i)
        item.investigation_id = linked[i.id].id if i.id in linked else None
        out.append(item)
    return out


@router.get("/unread/count")
async def unread_count(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
    since: datetime | None = None,
) -> dict[str, int]:
    """Every open page asks for this now and then, so it is one COUNT and nothing else."""
    stmt = select(func.count(Insight.id)).where(Insight.workspace_id == workspace.id, active_insights())
    if since:
        stmt = stmt.where(Insight.created_at > in_utc(since))
    return {"count": int(await db.scalar(stmt) or 0)}


async def _owned(db: AsyncSession, insight_id: uuid.UUID, workspace: Workspace) -> Insight:
    ins = await db.get(Insight, insight_id)
    if not ins or ins.workspace_id != workspace.id:
        raise HTTPException(404, "That finding no longer exists.")
    return ins


@router.post("/{insight_id}/dismiss")
async def dismiss(
    insight_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    ins = await _owned(db, insight_id, workspace)
    ins.dismissed_at = datetime.now(UTC)
    ins.acknowledged_by = user.id
    await db.commit()
    return {"status": "dismissed"}


@router.post("/{insight_id}/snooze")
async def snooze(
    insight_id: uuid.UUID,
    payload: SnoozeRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Hide a finding for N days. It comes back by itself after that."""
    ins = await _owned(db, insight_id, workspace)
    until = datetime.now(UTC) + timedelta(days=payload.days)
    ins.snoozed_until = until
    ins.acknowledged_by = user.id
    await db.commit()
    return {"status": "snoozed", "until": until.isoformat()}


@router.post("/{insight_id}/restore")
async def restore(
    insight_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Undo a dismiss or a snooze."""
    ins = await _owned(db, insight_id, workspace)
    ins.dismissed_at = ins.snoozed_until = ins.acknowledged_by = None
    await db.commit()
    return {"status": "restored"}


@router.post("/run", status_code=202)
@limiter.limit("6/minute")
async def run_now(
    request: Request,
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Look for changes in one dataset now instead of at the next load."""
    await ready_dataset(db, dataset_id, workspace)

    from app.database.session import AsyncSessionLocal
    from app.services.insights_service import scan_dataset

    async def _runner() -> None:
        async with one_scan(dataset_id), AsyncSessionLocal() as fresh_db:
            fresh_ds = await fresh_db.get(Dataset, dataset_id)
            if not fresh_ds:
                return
            try:
                await scan_dataset(fresh_db, fresh_ds)
            except Exception:
                logger.exception("Scan of dataset %s failed", dataset_id)

    after_answer(bg, db, _runner)
    return {"status": "queued", "dataset_id": str(dataset_id)}
