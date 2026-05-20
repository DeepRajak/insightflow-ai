"""Queries API — Phase 3 (AI chat + raw SQL)."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace
from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User, Workspace
from app.schemas.query import (
    AIQueryRequest,
    AIQueryResponse,
    QueryHistoryItem,
    SQLQueryRequest,
    SQLQueryResponse,
)
from app.services import query_service
from app.services.ai import service as ai_service

router = APIRouter()


@router.post("/ai", response_model=AIQueryResponse)
async def ai_query(
    payload: AIQueryRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AIQueryResponse:
    ds = await db.get(Dataset, payload.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status != "done":
        raise HTTPException(400, f"Dataset not ready (status={ds.eda_status})")

    return await ai_service.run_ai_query(
        db=db,
        user=user,
        dataset=ds,
        question=payload.question,
        conversation_history=payload.conversation_history or [],
    )


@router.post("/sql", response_model=SQLQueryResponse)
async def sql_query(
    payload: SQLQueryRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> SQLQueryResponse:
    ds = await db.get(Dataset, payload.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status != "done":
        raise HTTPException(400, f"Dataset not ready (status={ds.eda_status})")

    return await query_service.run_user_sql(db=db, user=user, dataset=ds, sql=payload.sql)


@router.get("", response_model=list[QueryHistoryItem])
async def list_queries(
    dataset_id: uuid.UUID,
    limit: int = 50,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[QueryHistoryItem]:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    res = await db.execute(
        select(Query)
        .where(Query.dataset_id == dataset_id)
        .order_by(Query.created_at.desc())
        .limit(min(limit, 200))
    )
    return [QueryHistoryItem.model_validate(q) for q in res.scalars()]


@router.post("/{query_id}/pin")
async def toggle_pin(
    query_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Toggle the is_pinned flag on a query — pinned queries surface in the
    dashboard sidebar as ready-to-drop chart widgets."""
    q = await db.get(Query, query_id)
    if not q:
        raise HTTPException(404, "Query not found")
    # Workspace check via the parent dataset
    ds = await db.get(Dataset, q.dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Query not found")
    q.is_pinned = not q.is_pinned
    await db.commit()
    return {"id": str(q.id), "is_pinned": q.is_pinned}
