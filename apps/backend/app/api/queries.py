"""Questions about a dataset: asked in words or as SQL, listed, pinned and verified."""

import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException, Request
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import ready_dataset
from app.config import settings
from app.database.session import get_db
from app.dependencies import get_current_user, get_current_workspace, get_workspace_to_ask
from app.middleware.rate_limit import limiter
from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User, Workspace
from app.schemas.query import (
    AIQueryRequest,
    AIQueryResponse,
    AIUsage,
    AskedQuestion,
    QueryHistoryItem,
    SQLQueryRequest,
    SQLQueryResponse,
)
from app.services import audit, query_service
from app.services.ai import budget
from app.services.ai import service as ai_service
from app.services.ai.answer_cache import WITHOUT_ROWS

router = APIRouter()


async def _dataset(db: AsyncSession, dataset_id: uuid.UUID, workspace: Workspace) -> Dataset:
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    return ds


async def _question(db: AsyncSession, query_id: uuid.UUID, workspace: Workspace) -> tuple[Query, Dataset]:
    """A stored question, without its result."""
    q = await db.get(Query, query_id, options=[WITHOUT_ROWS])
    ds = await db.get(Dataset, q.dataset_id) if q else None
    if not q or not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Question not found")
    return q, ds


@router.post("/ai", response_model=AIQueryResponse)
@limiter.limit("30/minute")
async def ai_query(
    request: Request,
    payload: AIQueryRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> AIQueryResponse:
    ds = await ready_dataset(db, payload.dataset_id, workspace)
    audit.record(db, workspace.id, user, "query.asked", payload.question, dataset=ds.name)
    await db.commit()  # before the answer, so a question that fails is on record too
    try:
        return await ai_service.run_ai_query(
            db=db,
            user=user,
            dataset=ds,
            question=payload.question,
            conversation_history=payload.conversation_history or [],
            staged=payload.staged,
        )
    except query_service.DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.post("/{query_id}/wording", response_model=AIQueryResponse)
@limiter.limit("30/minute")
async def finish_wording(
    request: Request,
    query_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> AIQueryResponse:
    """The second half of a staged answer. Asking again returns the same sentence and costs nothing."""
    q, ds = await _question(db, query_id, workspace)
    if q.user_id != user.id or q.type != "ai":
        raise HTTPException(403, "Only the person who asked this question can finish its answer.")
    try:
        return await ai_service.finish_wording(db, ds, q.id)
    except query_service.DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc


@router.get("/usage", response_model=AIUsage)
async def ai_usage(
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> AIUsage:
    limit = settings.WORKSPACE_DAILY_AI_CEILING
    used = await budget.used_today(db, workspace.id)
    return AIUsage(used=min(used, limit), limit=limit, resets_at=budget.resets_at())


@router.get("/mine", response_model=list[AskedQuestion])
async def my_questions(
    dataset_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[AskedQuestion]:
    ds = await _dataset(db, dataset_id, workspace)
    return await ai_service.my_questions(db, user, ds)


@router.post("/sql", response_model=SQLQueryResponse)
@limiter.limit("120/minute")
async def sql_query(
    request: Request,
    payload: SQLQueryRequest,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_workspace_to_ask),
    db: AsyncSession = Depends(get_db),
) -> SQLQueryResponse:
    ds = await ready_dataset(db, payload.dataset_id, workspace)
    audit.record(db, workspace.id, user, "query.sql", payload.sql, dataset=ds.name)
    await db.commit()
    return await query_service.run_user_sql(db=db, user=user, dataset=ds, sql=payload.sql)


@router.get("", response_model=list[QueryHistoryItem])
async def list_queries(
    dataset_id: uuid.UUID,
    limit: int = 50,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> list[QueryHistoryItem]:
    await _dataset(db, dataset_id, workspace)
    res = await db.execute(
        select(Query)
        .where(Query.dataset_id == dataset_id)
        .order_by(Query.created_at.desc())
        .limit(max(1, min(limit, 200)))
        .options(WITHOUT_ROWS)
    )
    return [QueryHistoryItem.model_validate(q) for q in res.scalars()]


@router.post("/{query_id}/pin")
async def toggle_pin(
    query_id: uuid.UUID,
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Pinned questions are offered first when someone adds a chart to a dashboard."""
    q, _ = await _question(db, query_id, workspace)
    q.is_pinned = not q.is_pinned
    await db.commit()
    return {"id": str(q.id), "is_pinned": q.is_pinned}


@router.post("/{query_id}/verify")
async def toggle_verified(
    query_id: uuid.UUID,
    user: User = Depends(get_current_user),
    workspace: Workspace = Depends(get_current_workspace),
    db: AsyncSession = Depends(get_db),
) -> dict:
    """Confirm an answer, or take that back.

    A verified answer's SQL is re-run whenever the same question comes up, and is
    shown to the AI as an example for other questions about this dataset.
    """
    q, ds = await _question(db, query_id, workspace)
    if not q.generated_sql or q.type != "ai":
        raise HTTPException(400, "Only an answered question can be verified")
    if q.verified_at:
        q.verified_at = q.verified_by = None
    else:
        q.verified_at, q.verified_by = datetime.now(UTC), user.id
    audit.record(
        db, workspace.id, user, "query.verified" if q.verified_at else "query.unverified", q.input_text, dataset=ds.name
    )
    await db.commit()
    return {"id": str(q.id), "is_verified": q.verified_at is not None}
