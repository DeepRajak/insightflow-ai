"""MCP-compatible HTTP endpoint surface.

We expose the InsightFlow tool surface under /api/mcp/* as plain REST endpoints
guarded by API key auth. Any MCP-capable agent (or just a HTTP client) can
invoke these tools. Tools available:

  - list_datasets
  - get_dataset_schema
  - get_dataset_metrics
  - query_dataset    (full NL→SQL pipeline)
  - run_sql          (raw SQL, sqlparse-validated)
  - get_insights
  - get_kpis

Auth: HTTP header `Authorization: Bearer ifk_...` resolves to the owning user.
A streamable-HTTP MCP server can be layered on top in a follow-up; this REST
shim already lets Claude Desktop / Cursor / any HTTP client connect via a
simple custom-MCP-server wrapper.
"""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, Header, HTTPException
from pydantic import BaseModel
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.api_keys import resolve_api_key
from app.database.session import get_db
from app.models.dataset import Dataset, Metric
from app.models.insight import Insight
from app.models.user import User, Workspace
from app.services import metrics_service, query_service
from app.services.ai import service as ai_service

router = APIRouter(prefix="/mcp", tags=["mcp"])


async def _auth(
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> tuple[User, AsyncSession]:
    if not authorization or not authorization.lower().startswith("bearer "):
        raise HTTPException(401, "Missing Bearer token")
    token = authorization.split(" ", 1)[1].strip()
    user = await resolve_api_key(token, db)
    if not user:
        raise HTTPException(401, "Invalid or revoked API key")
    return user, db


async def _user_workspace(user: User, db: AsyncSession) -> Workspace:
    res = await db.execute(select(Workspace).where(Workspace.owner_id == user.id).limit(1))
    ws = res.scalar_one_or_none()
    if not ws:
        raise HTTPException(500, "User has no workspace")
    return ws


@router.get("/tools")
async def list_tools(auth=Depends(_auth)) -> list[dict]:
    """Returns the MCP-style tool list. Useful for an MCP wrapper to discover capabilities."""
    return [
        {"name": "list_datasets", "description": "List datasets in your workspace"},
        {"name": "get_dataset_schema", "description": "Get the column schema of a dataset"},
        {"name": "get_dataset_metrics", "description": "Get the semantic layer (dimensions + measures)"},
        {"name": "query_dataset", "description": "Ask a natural-language question of a dataset"},
        {"name": "run_sql", "description": "Run a raw SQL SELECT (sqlparse-validated)"},
        {"name": "get_insights", "description": "Get recent insights (anomalies, trends)"},
        {"name": "get_kpis", "description": "Get auto-detected KPIs for a dataset"},
    ]


@router.get("/datasets")
async def mcp_list_datasets(auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    res = await db.execute(select(Dataset).where(Dataset.workspace_id == ws.id))
    return [
        {
            "id": str(d.id),
            "name": d.name,
            "source_type": d.source_type,
            "row_count": d.row_count,
            "eda_status": d.eda_status,
        }
        for d in res.scalars()
    ]


@router.get("/datasets/{dataset_id}/schema")
async def mcp_get_schema(dataset_id: uuid.UUID, auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != ws.id:
        raise HTTPException(404, "Dataset not found")
    return ds.schema_info or {}


@router.get("/datasets/{dataset_id}/metrics")
async def mcp_get_metrics(dataset_id: uuid.UUID, auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != ws.id:
        raise HTTPException(404, "Dataset not found")
    metrics = await metrics_service.list_metrics(db, dataset_id)
    return [
        {
            "kind": m.kind, "name": m.name, "expression": m.expression,
            "data_type": m.data_type, "format": m.format,
            "description": m.description,
        }
        for m in metrics
    ]


@router.get("/datasets/{dataset_id}/kpis")
async def mcp_get_kpis(dataset_id: uuid.UUID, auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != ws.id:
        raise HTTPException(404, "Dataset not found")
    return ds.kpis or []


class QueryDatasetRequest(BaseModel):
    dataset_id: uuid.UUID
    question: str


@router.post("/query")
async def mcp_query_dataset(payload: QueryDatasetRequest, auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    ds = await db.get(Dataset, payload.dataset_id)
    if not ds or ds.workspace_id != ws.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status != "done":
        raise HTTPException(400, f"Dataset not ready (status={ds.eda_status})")
    return await ai_service.run_ai_query(
        db=db, user=user, dataset=ds, question=payload.question, conversation_history=[]
    )


class RunSqlRequest(BaseModel):
    dataset_id: uuid.UUID
    sql: str


@router.post("/sql")
async def mcp_run_sql(payload: RunSqlRequest, auth=Depends(_auth)):
    user, db = auth
    ws = await _user_workspace(user, db)
    ds = await db.get(Dataset, payload.dataset_id)
    if not ds or ds.workspace_id != ws.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status != "done":
        raise HTTPException(400, "Dataset not ready")
    return await query_service.run_user_sql(db=db, user=user, dataset=ds, sql=payload.sql)


@router.get("/insights")
async def mcp_list_insights(auth=Depends(_auth), dataset_id: uuid.UUID | None = None, limit: int = 50):
    user, db = auth
    ws = await _user_workspace(user, db)
    stmt = select(Insight).where(Insight.workspace_id == ws.id).order_by(Insight.created_at.desc()).limit(min(limit, 200))
    if dataset_id:
        stmt = stmt.where(Insight.dataset_id == dataset_id)
    res = await db.execute(stmt)
    return [
        {
            "id": str(i.id), "dataset_id": str(i.dataset_id),
            "kind": i.kind, "severity": i.severity, "narrative": i.narrative,
            "evidence_data": i.evidence_data,
            "dismissed_at": i.dismissed_at.isoformat() if i.dismissed_at else None,
            "created_at": i.created_at.isoformat(),
        }
        for i in res.scalars()
    ]
