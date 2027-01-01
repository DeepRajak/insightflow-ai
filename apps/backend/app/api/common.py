"""What several routes share."""
from __future__ import annotations

import logging
import uuid
from collections.abc import Awaitable, Callable
from datetime import UTC, datetime
from typing import Any

from fastapi import BackgroundTasks, HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.user import Workspace

logger = logging.getLogger(__name__)


def after_answer(bg: BackgroundTasks, db: AsyncSession, work: Callable[..., Awaitable[Any]], *args: Any) -> None:
    """Run `work(*args)` once the answer is sent, and give the request's database connection back before that.

    FastAPI closes the session of a request only after its background work. A job can wait in a queue for
    minutes and opens a session of its own, so a few of them would use up every connection there is.
    """
    async def run() -> None:
        try:
            await db.close()
        except Exception as exc:  # no reason to drop the job
            logger.warning("A session did not close: %s", type(exc).__name__)
        await work(*args)

    bg.add_task(run)


async def ready_dataset(db: AsyncSession, dataset_id: uuid.UUID, workspace: Workspace) -> Dataset:
    """A dataset of this workspace that can answer questions now."""
    ds = await db.get(Dataset, dataset_id)
    if not ds or ds.workspace_id != workspace.id:
        raise HTTPException(404, "Dataset not found")
    if ds.eda_status == "failed":
        raise HTTPException(409, "The analysis of this dataset did not finish. Open the dataset and run it again first.")
    if ds.eda_status != "done":
        raise HTTPException(409, "This dataset is still being analysed. Try again in a moment.")
    return ds


def in_utc(moment: datetime | None) -> datetime | None:
    """A time sent without a zone is read as UTC. Postgres refuses to compare it otherwise."""
    return moment.replace(tzinfo=UTC) if moment and not moment.tzinfo else moment
