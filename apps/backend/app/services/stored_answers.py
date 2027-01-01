"""How much of what people asked is kept. The free database holds 0.5 GB for everybody.

What a dashboard shows is never touched.
"""
from __future__ import annotations

import logging
import uuid
from collections.abc import Collection
from typing import Any

from sqlalchemy import delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.query import Query

logger = logging.getLogger(__name__)

SQL_KEPT = 50  # typed queries of one person
ROWS_KEPT = 100  # answers of one workspace that keep their rows. The sentence, the SQL and the receipt always stay
_BATCH = 50  # for one visit, so that an old account is tidied in steps


async def _on_a_dashboard(db: AsyncSession, workspaces: Collection[uuid.UUID]) -> set[str]:
    layouts = await db.scalars(select(Dashboard.layout_json).where(Dashboard.workspace_id.in_(workspaces)))
    return {
        str(w.get("query_id")).lower() for layout in layouts for w in layout or [] if isinstance(w, dict) and w.get("query_id")
    }


async def _older_than(db: AsyncSession, kept: int, *of: Any) -> Any:
    """When the last one that is kept was made. None when there are not that many."""
    return await db.scalar(
        select(Query.created_at).join(Dataset, Dataset.id == Query.dataset_id).where(*of)
        .order_by(Query.created_at.desc()).offset(kept - 1).limit(1)
    )


async def forget_old_sql(db: AsyncSession, user_id: uuid.UUID) -> None:
    """Delete typed queries beyond the newest. A failure only leaves them for the next time."""
    mine = (Query.user_id == user_id, Query.type == "sql")
    try:
        since = await _older_than(db, SQL_KEPT, *mine)
        if since is None:
            return
        old = (await db.execute(
            select(Query.id, Dataset.workspace_id).join(Dataset, Dataset.id == Query.dataset_id)
            .where(*mine, Query.created_at < since, Query.verified_at.is_(None), Query.is_pinned.is_(False))
            .order_by(Query.created_at.desc()).limit(_BATCH)
        )).all()
        if old:
            shown = await _on_a_dashboard(db, {q.workspace_id for q in old})
            await db.execute(delete(Query).where(Query.id.in_([q.id for q in old if str(q.id) not in shown])))
        await db.commit()
    except Exception as exc:
        logger.warning("Could not delete old queries: %s", type(exc).__name__)
        await db.rollback()


async def forget_old_rows(db: AsyncSession, workspace_id: uuid.UUID) -> None:
    """Leave out the rows of older answers, which their SQL can bring back. A failure only leaves them for the next time."""
    answers = (Dataset.workspace_id == workspace_id, Query.type == "ai")
    try:
        since = await _older_than(db, ROWS_KEPT, *answers)
        if since is None:
            return
        old = (await db.execute(
            select(Query.id, Query.result_data["columns"].label("columns")).join(Dataset, Dataset.id == Query.dataset_id)
            .where(*answers, Query.created_at < since, Query.result_data["rows"].as_string().is_not(None))
            .order_by(Query.created_at.desc()).limit(_BATCH)
        )).all()
        if old:
            shown = await _on_a_dashboard(db, [workspace_id])
            for q in old:
                if str(q.id) not in shown:
                    await db.execute(update(Query).where(Query.id == q.id).values(result_data={"columns": q.columns or []}))
        await db.commit()
    except Exception as exc:
        logger.warning("Could not shorten old answers: %s", type(exc).__name__)
        await db.rollback()
