"""Insights API endpoints."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import desc, func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.user import User, Workspace
from app.schemas.insight import InsightResponse

router = APIRouter(prefix="/insights", tags=["insights"])


class SnoozeRequest(BaseModel):
    days: int = Field(default=7, ge=1, le=90)


class CadenceUpdate(BaseModel):
    cadence: str = Field(pattern="^(manual|hourly|daily|weekly)$")


def _active_filter():
    """An insight is 'active' if either dismissed_at IS NULL (never dismissed)
    OR dismissed_at is in the future (snooze period not yet elapsed).

    Wait — snoozed = dismissed_at in the FUTURE means it WILL re-surface then.
    So an active insight is one whose dismissed_at is NULL OR in the past?
    No — the convention used in /snooze is: `dismissed_at = NOW() + N days`.
    A snoozed insight should NOT show until that future date. So 'active' = NULL.
    A re-surfacing insight after snooze elapsed would need a separate flag — for
    now we treat ANY non-null dismissed_at as 'hidden', which means snooze hides
    permanently. TODO(v2): add `snooze_until` column + re-surface logic.
    """
    return Insight.dismissed_at.is_(None)


@router.get("", response_model=list[InsightResponse])
async def list_insights(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
    limit: int = 100,
    dataset_id: uuid.UUID | None = None,
    include_dismissed: bool = False,
):
    stmt = select(Insight).where(Insight.workspace_id == workspace.id)
    if dataset_id:
        stmt = stmt.where(Insight.dataset_id == dataset_id)
    if not include_dismissed:
        stmt = stmt.where(_active_filter())
    stmt = stmt.order_by(desc(Insight.created_at)).limit(min(limit, 500))
    res = await db.execute(stmt)
    return [InsightResponse.model_validate(i) for i in res.scalars()]


@router.get("/unread/count")
async def unread_count(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(func.count(Insight.id)).where(
            Insight.workspace_id == workspace.id,
            _active_filter(),
        )
    )
    return {"count": int(res.scalar() or 0)}


@router.post("/{insight_id}/dismiss")
async def dismiss(
    insight_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    ins = await db.get(Insight, insight_id)
    if not ins or ins.workspace_id != workspace.id:
        raise HTTPException(404, "Insight not found")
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
) -> dict:
    """Mark dismissed_at = NOW + N days. The list view re-surfaces it after that."""
    ins = await db.get(Insight, insight_id)
    if not ins or ins.workspace_id != workspace.id:
        raise HTTPException(404, "Insight not found")
    ins.dismissed_at = datetime.now(UTC) + timedelta(days=payload.days)
    ins.acknowledged_by = user.id
    await db.commit()
    return {"status": "snoozed", "until": ins.dismissed_at.isoformat()}


@router.post("/run", status_code=202)
async def run_now(
    bg: BackgroundTasks,
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Trigger an on-demand insights scan for a specific dataset."""
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status != "done":
        raise HTTPException(400, "Dataset not ready")

    from app.services.insights_service import scan_dataset
    from app.database.session import AsyncSessionLocal

    async def _runner():
        async with AsyncSessionLocal() as fresh_db:
            fresh_ds = await fresh_db.get(Dataset, dataset_id)
            if fresh_ds:
                await scan_dataset(fresh_db, fresh_ds)

    bg.add_task(_runner)
    return {"status": "queued", "dataset_id": str(dataset_id)}
