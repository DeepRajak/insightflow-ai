"""Dashboards: create, arrange, share."""

import uuid
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.middleware.rate_limit import limiter
from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User, Workspace
from app.services import audit, dashboard_service

router = APIRouter(prefix="/dashboards", tags=["dashboards"])

Name = Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=255)]


class DashboardCreate(BaseModel):
    name: Name


class DashboardUpdate(BaseModel):
    name: Name | None = None
    layout_json: list[Any] | None = None
    # The version this change was made to. Without it, the last one to save wins.
    version: str | None = None


class ShareRequest(BaseModel):
    days: Literal[7, 30, 90] | None = 30
    include_queries: bool = False


class ChartAdd(BaseModel):
    query_id: uuid.UUID


async def _owned(db: AsyncSession, dashboard_id: uuid.UUID, workspace: Workspace, *, lock: bool = False) -> Dashboard:
    """With `lock`, the next change to it waits until this one is saved."""
    d = await db.get(Dashboard, dashboard_id, with_for_update=lock or None)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    return d


async def _refuse_private(db: AsyncSession, d: Dashboard, layout: list[dict[str, Any]]) -> None:
    """Nothing private goes onto a page that anyone with the link can read."""
    private = await dashboard_service.private_widgets(db, layout, d.workspace_id) if dashboard_service.shared(d) else []
    if private:
        raise HTTPException(
            409,
            f'Anyone with the link can see this dashboard, and "{private[0]}" shows a private column. '
            "Leave it out, or stop sharing first.",
        )


async def _item(db: AsyncSession, d: Dashboard) -> dict[str, Any]:
    return (await dashboard_service.list_items(db, [d], d.workspace_id))[0]


@router.get("")
async def list_dashboards(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[dict[str, Any]]:
    boards = await db.scalars(
        select(Dashboard).where(Dashboard.workspace_id == workspace.id).order_by(Dashboard.created_at.desc())
    )
    return await dashboard_service.list_items(db, list(boards), workspace.id)


@router.post("", status_code=201)
async def create_dashboard(
    payload: DashboardCreate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    d = Dashboard(workspace_id=workspace.id, user_id=user.id, name=payload.name, layout_json=[])
    db.add(d)
    await db.commit()
    await db.refresh(d)
    return await _item(db, d)


@router.get("/{dashboard_id}")
async def get_dashboard(
    dashboard_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    d = await _owned(db, dashboard_id, workspace)
    page = await dashboard_service.view(db, d)
    return {**await _item(db, d), **page}


@router.put("/{dashboard_id}")
async def update_dashboard(
    dashboard_id: uuid.UUID,
    payload: DashboardUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    d = await _owned(db, dashboard_id, workspace)
    if payload.version:
        await db.refresh(d, with_for_update=True)  # two saves at once are looked at one after the other
        if payload.version != dashboard_service.version(d):
            raise HTTPException(
                409, "Someone else changed this dashboard since you opened it. Reload the page, then make your change again."
            )
    if payload.name is not None:
        d.name = payload.name
    if payload.layout_json is not None:
        try:
            layout = dashboard_service.clean_layout(payload.layout_json)
            await dashboard_service.check_sources(
                db, layout, dashboard_service.known_widgets(d.layout_json), workspace.id
            )
        except dashboard_service.BadLayout as exc:
            raise HTTPException(400, str(exc)) from exc
        await _refuse_private(db, d, layout)
        d.layout_json = layout
    await db.commit()
    await db.refresh(d)
    return await _item(db, d)


@router.post("/{dashboard_id}/charts")
async def add_chart(
    dashboard_id: uuid.UUID,
    payload: ChartAdd,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    """Put an answer at the end of a dashboard. One that is on it already changes nothing."""
    answer = (await db.execute(
        select(Query.generated_sql).join(Dataset, Dataset.id == Query.dataset_id)
        .where(Dataset.workspace_id == workspace.id, Query.id == payload.query_id)
    )).first()
    if not answer:
        raise HTTPException(404, "This answer is not in this workspace any more.")
    if not answer.generated_sql:
        raise HTTPException(400, "This answer has no query behind it, so it cannot go on a dashboard.")
    d = await _owned(db, dashboard_id, workspace, lock=True)
    try:
        layout = dashboard_service.with_chart(d.layout_json, payload.query_id)
    except dashboard_service.BadLayout as exc:
        raise HTTPException(400, str(exc)) from exc
    if layout:
        await _refuse_private(db, d, layout)
        d.layout_json = layout
        await db.commit()
    return {"id": str(d.id), "name": d.name}


@router.delete("/{dashboard_id}")
async def delete_dashboard(
    dashboard_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    d = await _owned(db, dashboard_id, workspace)
    audit.record(db, workspace.id, user, "dashboard.deleted", d.name, thing=d)
    await db.delete(d)
    await db.commit()
    return {"status": "deleted"}


@router.post("/{dashboard_id}/share")
async def share_dashboard(
    dashboard_id: uuid.UUID,
    payload: ShareRequest | None = None,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    """Make a new public link. Any earlier one stops working."""
    d = await _owned(db, dashboard_id, workspace)
    wanted = payload or ShareRequest()
    private = await dashboard_service.private_widgets(
        db, dashboard_service.known_widgets(d.layout_json), workspace.id
    )
    if private:
        raise HTTPException(409, f'"{private[0]}" shows a private column. Remove it from the dashboard before sharing.')
    dashboard_service.open_link(d, days=wanted.days, include_queries=wanted.include_queries)
    audit.record(db, workspace.id, user, "dashboard.shared", d.name, days=wanted.days, sql=wanted.include_queries, thing=d)
    await db.commit()
    await db.refresh(d)
    return await _item(db, d)


@router.delete("/{dashboard_id}/share")
async def unshare_dashboard(
    dashboard_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    d = await _owned(db, dashboard_id, workspace)
    if d.is_public:
        dashboard_service.close_link(d)
        audit.record(db, workspace.id, user, "dashboard.unshared", d.name, thing=d)
        await db.commit()
        await db.refresh(d)
    return await _item(db, d)


public_router = APIRouter(tags=["dashboards-public"])


@public_router.get("/d/{slug}")
@limiter.limit("60/minute")
async def get_public_dashboard(request: Request, slug: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    found = await dashboard_service.public_view(db, slug)
    if not found:
        raise HTTPException(404, "This link has expired or was turned off.")
    return found
