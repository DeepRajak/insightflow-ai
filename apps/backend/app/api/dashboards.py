"""Dashboard CRUD + pinning + public share."""
from __future__ import annotations

import secrets
import uuid

from fastapi import APIRouter, Depends, HTTPException
from pydantic import BaseModel, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User, Workspace

router = APIRouter(prefix="/dashboards", tags=["dashboards"])


async def _hydrate_widgets(
    db: AsyncSession, layout: list, workspace_id: uuid.UUID
) -> list:
    """Hydrate chart widgets with their query results — workspace-scoped.

    Batches Query lookups to avoid N+1, and enforces that every chart widget's
    underlying query lives in a dataset that belongs to the given workspace.
    Widgets pointing at queries outside the workspace are silently dropped
    (defence-in-depth: a stale layout_json should not leak cross-workspace data).
    """
    query_ids: list[uuid.UUID] = []
    for w in layout:
        if w.get("type") == "chart" and w.get("query_id"):
            try:
                query_ids.append(uuid.UUID(w["query_id"]))
            except (ValueError, TypeError):
                continue

    if not query_ids:
        # No charts to hydrate — return widgets as-is (text/kpi/filter)
        return list(layout)

    # Join queries → datasets so we can workspace-filter in a single round-trip
    stmt = (
        select(Query, Dataset.workspace_id)
        .join(Dataset, Dataset.id == Query.dataset_id)
        .where(Query.id.in_(query_ids), Dataset.workspace_id == workspace_id)
    )
    res = await db.execute(stmt)
    by_id = {str(q.id): q for q, _ in res.all()}

    out: list = []
    for w in layout:
        if w.get("type") == "chart" and w.get("query_id"):
            q = by_id.get(str(w["query_id"]))
            if q is None:
                # Query was deleted, moved to another workspace, or never belonged here.
                # Render an empty placeholder so the layout stays stable.
                out.append({**w, "missing": True})
                continue
            out.append({
                **w,
                "input_text": q.input_text,
                "generated_sql": q.generated_sql,
                "chart_config": q.chart_config,
                "result_data": q.result_data,
                "ai_insight": q.ai_insight,
            })
        else:
            out.append(w)
    return out


class DashboardCreate(BaseModel):
    name: str = Field(min_length=1, max_length=255)


class DashboardUpdate(BaseModel):
    name: str | None = None
    layout_json: list | None = None


class DashboardResponse(BaseModel):
    id: uuid.UUID
    name: str
    layout_json: list
    is_public: bool
    public_slug: str | None
    created_at: str
    updated_at: str


def _to_resp(d: Dashboard) -> dict:
    return {
        "id": str(d.id),
        "name": d.name,
        "layout_json": d.layout_json or [],
        "is_public": d.is_public,
        "public_slug": d.public_slug,
        "created_at": d.created_at.isoformat(),
        "updated_at": d.updated_at.isoformat(),
    }


@router.get("")
async def list_dashboards(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(Dashboard).where(Dashboard.workspace_id == workspace.id).order_by(Dashboard.created_at.desc())
    )
    return [_to_resp(d) for d in res.scalars()]


@router.post("", status_code=201)
async def create_dashboard(
    payload: DashboardCreate,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    dashboard = Dashboard(workspace_id=workspace.id, user_id=user.id, name=payload.name, layout_json=[])
    db.add(dashboard)
    await db.commit()
    await db.refresh(dashboard)
    return _to_resp(dashboard)


@router.get("/{dashboard_id}")
async def get_dashboard(
    dashboard_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    d = await db.get(Dashboard, dashboard_id)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    widgets = await _hydrate_widgets(db, list(d.layout_json or []), workspace.id)
    return {**_to_resp(d), "widgets": widgets}


@router.put("/{dashboard_id}")
async def update_dashboard(
    dashboard_id: uuid.UUID,
    payload: DashboardUpdate,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    d = await db.get(Dashboard, dashboard_id)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    if payload.name is not None:
        d.name = payload.name
    if payload.layout_json is not None:
        d.layout_json = payload.layout_json
    await db.commit()
    await db.refresh(d)
    return _to_resp(d)


@router.delete("/{dashboard_id}")
async def delete_dashboard(
    dashboard_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    d = await db.get(Dashboard, dashboard_id)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    await db.delete(d)
    await db.commit()
    return {"status": "deleted"}


@router.post("/{dashboard_id}/share")
async def toggle_share(
    dashboard_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    d = await db.get(Dashboard, dashboard_id)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    d.is_public = not d.is_public
    if d.is_public and not d.public_slug:
        d.public_slug = secrets.token_urlsafe(9)
    await db.commit()
    await db.refresh(d)
    return _to_resp(d)


@router.post("/queries/{query_id}/pin")
async def pin_to_dashboard(
    query_id: uuid.UUID,
    dashboard_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
):
    """Add a query as a widget on the dashboard.

    Verifies BOTH the dashboard AND the query's parent dataset belong to the
    caller's workspace — otherwise an attacker could embed any query they know
    the UUID of into their own dashboard.
    """
    d = await db.get(Dashboard, dashboard_id)
    if not d or d.workspace_id != workspace.id:
        raise HTTPException(404, "Dashboard not found")
    q = await db.get(Query, query_id)
    if not q:
        raise HTTPException(404, "Query not found")
    # Workspace check on the query via its dataset
    ds = await db.get(Dataset, q.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Query not found")
    layout = list(d.layout_json or [])
    if any(w.get("query_id") == str(query_id) for w in layout):
        return _to_resp(d)
    layout.append({"type": "chart", "query_id": str(query_id)})
    d.layout_json = layout
    q.is_pinned = True
    await db.commit()
    await db.refresh(d)
    return _to_resp(d)


public_router = APIRouter(tags=["dashboards-public"])


@public_router.get("/d/{slug}")
async def get_public_dashboard(slug: str, db: AsyncSession = Depends(get_db)):
    res = await db.execute(
        select(Dashboard).where(Dashboard.public_slug == slug, Dashboard.is_public.is_(True))
    )
    d = res.scalar_one_or_none()
    if not d:
        raise HTTPException(404, "Public dashboard not found")
    # Workspace-scoped hydration: even on the public surface, only queries from
    # the dashboard's OWN workspace are surfaced — never bleed cross-workspace data.
    widgets = await _hydrate_widgets(db, list(d.layout_json or []), d.workspace_id)
    return {
        "name": d.name,
        "widgets": widgets,
        "created_at": d.created_at.isoformat(),
    }
