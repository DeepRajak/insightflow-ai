"""Dataset worker: runs after an upload, a new connection or a reprocess."""
from __future__ import annotations

import asyncio
import logging
import time
import uuid
from collections.abc import Callable

from sqlalchemy import update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import AsyncSessionLocal
from app.models.dataset import Dataset
from app.services import insights_service, pipeline
from app.services.connectors.errors import is_panic
from app.services.query_service import DataUnavailable
from app.services.recovery import INTERRUPTED

logger = logging.getLogger(__name__)

UNEXPECTED = "Something went wrong while working through this data. Try again."

# Datasets with a load queued or running in this process, and when it was asked for. The stored status
# cannot tell a slow load from a lost one. There is one process, and it closes interrupted work at start-up.
_loads: dict[str, float] = {}
_HANGS_AFTER_S = 15 * 60  # the last resort, for a load that never ends


def claim(dataset_id: str) -> bool:
    """Take a dataset for one load. False while another has it."""
    asked = _loads.get(dataset_id)
    if asked is not None and time.monotonic() - asked < _HANGS_AFTER_S:
        return False
    _loads[dataset_id] = time.monotonic()
    return True


def release(dataset_id: str) -> None:
    _loads.pop(dataset_id, None)


async def run_eda_pipeline_impl(dataset_id: str) -> None:
    """Load, clean, profile and summarise a dataset, then look for changes in it."""
    claimed = _loads.get(dataset_id)

    def still_ours() -> bool:
        """Another load may have taken over from one that was thought lost."""
        return _loads.get(dataset_id) == claimed

    try:
        await _run(dataset_id, still_ours)
    finally:
        if still_ours():
            release(dataset_id)


async def _run(dataset_id: str, still_ours: Callable[[], bool]) -> None:
    ds_id = uuid.UUID(dataset_id)
    async with AsyncSessionLocal() as db:
        ds = await db.get(Dataset, ds_id)
        if not ds:
            logger.warning("Dataset %s not found", dataset_id)
            return
        try:
            ds.eda_status = "running"
            await db.commit()
            await pipeline.refresh_dataset(db, ds, introduce=True)
            await _scan(db, ds)
            if still_ours():
                # Last, so the page never says "ready" while parts are still missing.
                await db.execute(update(Dataset).where(Dataset.id == ds_id).values(eda_status="done"))
                await db.commit()
        except pipeline.Superseded:
            logger.info("Another load of %s took over", dataset_id)
        except BaseException as exc:
            # Not only Exceptions: a fault inside a Rust library or a stopped task would leave "running" for ever.
            logger.exception("Analysis failed for dataset %s", dataset_id)
            if still_ours():
                await _failed(ds_id, _reason(exc))
            if not isinstance(exc, Exception) and not is_panic(exc):
                raise


async def _scan(db: AsyncSession, ds: Dataset) -> None:
    try:
        await insights_service.scan_dataset(db, ds)
    except Exception:
        logger.exception("First scan failed for dataset %s", ds.id)
        await db.rollback()


def _reason(exc: BaseException) -> str:
    if isinstance(exc, DataUnavailable):
        return str(exc)
    return INTERRUPTED if isinstance(exc, asyncio.CancelledError) else UNEXPECTED


async def _failed(dataset_id: uuid.UUID, reason: str) -> None:
    # A fresh session, so a broken one cannot stop the status being saved.
    async with AsyncSessionLocal() as db:
        ds = await db.get(Dataset, dataset_id)
        if ds:
            ds.eda_status, ds.ai_summary = "failed", reason
            if ds.source_type in insights_service.CONNECTED:
                ds.source_error = reason
            await db.commit()
