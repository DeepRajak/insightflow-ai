"""Reuse a recent answer when the same question is asked again.

This replaced a vector-similarity cache. Embeddings put "revenue in March" and
"revenue in May" close together, so it could serve one month's answer for the
other. Two questions now match only when every meaningful word is the same.
"""
from __future__ import annotations

import hashlib
import json
import re
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm import defer, undefer

from app.models.dataset import Dataset
from app.models.query import Query

CACHE_TTL = timedelta(hours=24)

# For questions that are only listed or compared. A stored result can hold a thousand rows.
WITHOUT_ROWS = defer(Query.result_data, raiseload=True)

_FILLER = frozenset(
    "a an the is are was were be been do does did what whats which show me us give tell list "
    "please can could you i we my our of for in on at to and by with there it "
    "that this get find display see want know would like about".split()
)


def question_key(question: str) -> tuple[str, ...]:
    """Words that carry meaning, in order. Order matters: "A over B" is not "B over A"."""
    words = re.findall(r"[<>=!+*/]+|[\w.%-]+", question.lower().replace("'s", ""))
    return tuple(w.strip(".-") for w in words if w.strip(".-") and w not in _FILLER)


def same_question(a: str, b: str) -> bool:
    key = question_key(a)
    return bool(key) and key == question_key(b)


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def definitions_key(metrics: Iterable[Any], notes: str | None) -> str:
    """Changes whenever a definition or house rule does, so older answers stop being reused."""
    rows = sorted([m.name, m.kind, m.expression, m.format or ""] for m in metrics)
    return hashlib.sha256(json.dumps([rows, notes or ""]).encode()).hexdigest()[:16]


async def find_verified(
    db: AsyncSession, dataset_id: uuid.UUID, question: str, definitions: str
) -> Query | None:
    """An answer a person has checked. Its SQL is trusted and re-run on current data.

    What they checked was the answer under the definitions of that day, so it has to be
    checked again once those change.
    """
    for q in await list_verified(db, dataset_id, limit=200):
        then = (q.evidence or {}).get("definitions", definitions)
        if then == definitions and same_question(q.input_text or "", question):
            return q
    return None


async def list_verified(db: AsyncSession, dataset_id: uuid.UUID, limit: int = 5) -> list[Query]:
    res = await db.execute(
        select(Query)
        .where(Query.dataset_id == dataset_id, Query.verified_at.is_not(None))
        .order_by(Query.verified_at.desc())
        .limit(limit)
        .options(WITHOUT_ROWS)
    )
    return list(res.scalars())


async def find_recent(
    db: AsyncSession, dataset: Dataset, question: str, definitions: str
) -> Query | None:
    """A recent answer that is still current: same data, same definitions."""
    since = datetime.now(UTC) - CACHE_TTL
    if dataset.last_refreshed:
        since = max(since, _aware(dataset.last_refreshed))
    res = await db.execute(
        select(Query)
        .where(
            Query.dataset_id == dataset.id,
            Query.type == "ai",
            Query.generated_sql.is_not(None),
            Query.cache_hit.is_(False),  # a reused answer is as old as the first one
            Query.created_at >= since,
        )
        .order_by(Query.created_at.desc())
        .limit(100)
        .options(WITHOUT_ROWS)
    )
    for q in res.scalars():
        receipt = q.evidence or {}
        current = not receipt.get("from_conversation") and receipt.get("definitions") == definitions
        if current and same_question(q.input_text or "", question):
            return await with_rows(db, q.id)
    return None


async def with_rows(db: AsyncSession, query_id: uuid.UUID) -> Query:
    """The stored question as it is now, with its result."""
    res = await db.execute(
        select(Query).where(Query.id == query_id)
        .options(undefer(Query.result_data)).execution_options(populate_existing=True)
    )
    return res.scalar_one()


async def asked_by(db: AsyncSession, user_id: uuid.UUID, dataset_id: uuid.UUID, limit: int = 20) -> list[Query]:
    """Someone's own latest questions about a dataset, oldest first, without their results."""
    res = await db.execute(
        select(Query)
        .where(Query.dataset_id == dataset_id, Query.user_id == user_id, Query.type == "ai")
        .order_by(Query.created_at.desc())
        .limit(limit)
        .options(WITHOUT_ROWS)
    )
    return list(res.scalars())[::-1]
