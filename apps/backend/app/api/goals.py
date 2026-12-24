"""Goals on a measure."""
from __future__ import annotations

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import ready_dataset
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.monitoring import Goal
from app.models.user import User, Workspace
from app.services import audit, goal_service, metrics_service
from app.services.investigation.engine import CannotInvestigate
from app.services.profile import build_profile, humanise
from app.services.query_service import DataUnavailable, QueryError

router = APIRouter(tags=["goals"])
MAX_GOALS = 50


class GoalCreate(BaseModel):
    dataset_id: uuid.UUID
    metric: str = Field(max_length=100)
    grain: Literal["week", "month"]
    target: float = Field(gt=0, lt=1e15, allow_inf_nan=False)
    direction: Literal["at_least", "at_most"] = "at_least"


class GoalUpdate(BaseModel):
    target: float = Field(gt=0, lt=1e15, allow_inf_nan=False)


@router.get("/goals")
async def list_goals(
    workspace: Workspace = Depends(get_current_workspace), db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    return await goal_service.list_goals(db, workspace.id)


@router.get("/sources/{dataset_id}/goals/options")
async def goal_options(
    dataset_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ds = await ready_dataset(db, dataset_id, workspace)
    try:
        return await goal_service.options(db, ds)
    except DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/goals", status_code=201)
async def create_goal(
    payload: GoalCreate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    ds = await ready_dataset(db, payload.dataset_id, workspace)
    if (await db.scalar(select(func.count(Goal.id)).where(Goal.workspace_id == workspace.id)) or 0) >= MAX_GOALS:
        raise HTTPException(409, f"This workspace has {MAX_GOALS} goals, which is the most it can have. Delete one you no longer follow first.")
    twin = await db.scalar(select(Goal.id).where(
        Goal.dataset_id == ds.id, Goal.metric == payload.metric, Goal.grain == payload.grain,
        Goal.direction == payload.direction,
    ).limit(1))
    if twin:
        raise HTTPException(409, "There is already a goal for this measure and period. Change that one.")
    profile = build_profile(ds, await metrics_service.list_metrics(db, ds.id))
    try:
        progress = await goal_service.measure_progress(
            ds, profile, metric=payload.metric, grain=payload.grain, target=payload.target,
            direction=payload.direction,
        )
    except DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except (goal_service.CannotTrack, CannotInvestigate, QueryError) as exc:
        raise HTTPException(400, str(exc)) from exc
    goal = Goal(
        workspace_id=workspace.id, dataset_id=ds.id, user_id=user.id, metric=payload.metric,
        grain=payload.grain, target=payload.target, direction=payload.direction, progress=progress,
    )
    db.add(goal)
    audit.record(db, workspace.id, user, "goal.created", f"{progress['metric_label']} in {ds.name}",
                 goal=payload.target, each=payload.grain, thing=goal)
    await db.commit()
    await db.refresh(goal)
    return goal_service.as_dict(goal, ds.name)


async def _owned(db: AsyncSession, goal_id: uuid.UUID, workspace: Workspace) -> Goal:
    goal = await db.get(Goal, goal_id)
    if not goal or goal.workspace_id != workspace.id:
        raise HTTPException(404, "Goal not found")
    return goal


def _name(goal: Goal) -> str:
    return (goal.progress or {}).get("metric_label") or humanise(goal.metric)


@router.put("/goals/{goal_id}")
async def update_goal(
    goal_id: uuid.UUID,
    payload: GoalUpdate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    goal = await _owned(db, goal_id, workspace)
    ds = await ready_dataset(db, goal.dataset_id, workspace)
    audit.record(db, workspace.id, user, "goal.updated", f"{_name(goal)} in {ds.name}", was=goal.target, now=payload.target, thing=goal)
    goal.target = payload.target
    profile = build_profile(ds, await metrics_service.list_metrics(db, ds.id))
    try:
        await goal_service.update(db, goal, ds, profile, announce=False)
    except DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    await db.commit()
    return goal_service.as_dict(goal, ds.name)


@router.delete("/goals/{goal_id}")
async def delete_goal(
    goal_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    goal = await _owned(db, goal_id, workspace)
    audit.record(db, workspace.id, user, "goal.deleted", _name(goal), goal=goal.target, each=goal.grain, thing=goal)
    await db.delete(goal)
    await db.commit()
    return {"status": "deleted"}
