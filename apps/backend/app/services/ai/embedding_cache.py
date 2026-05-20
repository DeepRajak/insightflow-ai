"""pgvector embedding cache for AI queries."""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import text
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.query import AIQueryCache, Query
from app.services.ai.router import embed

logger = logging.getLogger(__name__)

COSINE_THRESHOLD = 0.08  # pgvector cosine distance ≈ 1 - cosine_sim. 0.08 ≈ 0.92 similarity.
CACHE_TTL_SECONDS = 3600


def _vector_literal(vec: list[float]) -> str:
    """pgvector text format: '[1.0,2.0,…]' — no spaces required, brackets needed."""
    return "[" + ",".join(f"{v:.7g}" for v in vec) + "]"


async def lookup(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    dataset_id: uuid.UUID,
    question: str,
) -> Query | None:
    """Return the cached Query if a near-duplicate question was asked within TTL."""
    vec, _ = await embed(question)
    if not vec or all(v == 0.0 for v in vec):
        return None
    sql = text(
        """
        SELECT q.id FROM ai_query_cache c
        JOIN queries q ON q.id = c.query_id
        WHERE c.user_id = :uid AND c.dataset_id = :did
          AND c.expires_at > NOW()
          AND (c.embedding <=> CAST(:emb AS vector)) < :threshold
        ORDER BY (c.embedding <=> CAST(:emb AS vector)) ASC
        LIMIT 1
        """
    )
    result = await db.execute(
        sql,
        {
            "uid": str(user_id),
            "did": str(dataset_id),
            "emb": _vector_literal(vec),
            "threshold": COSINE_THRESHOLD,
        },
    )
    row = result.mappings().first()
    if not row:
        return None
    return await db.get(Query, row["id"])


async def store(
    db: AsyncSession,
    *,
    user_id: uuid.UUID,
    dataset_id: uuid.UUID,
    question: str,
    query_id: uuid.UUID,
) -> None:
    vec, _ = await embed(question)
    cache_row = AIQueryCache(
        user_id=user_id,
        dataset_id=dataset_id,
        question=question,
        embedding=vec,
        query_id=query_id,
        expires_at=datetime.now(UTC) + timedelta(seconds=CACHE_TTL_SECONDS),
    )
    db.add(cache_row)
    await db.commit()


async def purge_expired(db: AsyncSession) -> int:
    res = await db.execute(
        text("DELETE FROM ai_query_cache WHERE expires_at < NOW() RETURNING id")
    )
    rows = res.fetchall()
    await db.commit()
    return len(rows)
