"""The schedule: read the sources that are due again, look for changes, then send the Brief.

Two things start it: the server itself while it is awake (`scheduler.py`), and a signed request from
outside (`api/internal_cron.py`). What is due is worked out from the times stored with each dataset and
each delivery, so neither repeats what the other has done, and a restart repeats nothing.
"""
from __future__ import annotations

import logging
import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy import and_, or_, select

from app.models.dataset import Dataset
from app.models.sharing import DeliveryChannel
from app.services import insights_service
from app.services.delivery_service import deliver_due
from app.utils.scan_lock import one_scan

logger = logging.getLogger(__name__)

PERIODS = {"hourly": timedelta(hours=1), "daily": timedelta(days=1), "weekly": timedelta(days=7)}
# How much too early a request from outside may come. Such a clock drifts, and it asks only once.
_FROM_OUTSIDE = {"hourly": timedelta(minutes=10), "daily": timedelta(hours=4), "weekly": timedelta(days=1)}
_MOST_PER_WORKSPACE = 10  # in one pass, so that one workspace cannot hold up the others


async def _due_datasets(cadence: str, before: datetime) -> list[uuid.UUID]:
    from app.database.session import AsyncSessionLocal

    def older(moment):
        return or_(moment.is_(None), moment < before)

    async with AsyncSessionLocal() as db:
        rows = (await db.execute(
            select(Dataset.id, Dataset.workspace_id).where(
                Dataset.refresh_cadence == cadence,
                or_(
                    # A source that failed is tried again, so one bad night does not end the schedule.
                    # Someone may have loaded it by hand since the last check, and that counts too.
                    and_(
                        Dataset.source_type.in_(insights_service.CONNECTED), Dataset.eda_status.in_(("done", "failed")),
                        older(Dataset.last_scanned_at), older(Dataset.last_refreshed),
                    ),
                    # A file only changes when someone uploads another.
                    and_(
                        Dataset.source_type.not_in(insights_service.CONNECTED), Dataset.eda_status == "done",
                        or_(Dataset.last_scanned_at.is_(None), Dataset.last_scanned_at < Dataset.last_refreshed),
                    ),
                ),
            ).order_by(Dataset.last_scanned_at.nulls_first(), Dataset.created_at)
        )).all()
    taken: dict[uuid.UUID, int] = {}
    due = []
    for dataset_id, workspace_id in rows:
        taken[workspace_id] = taken.get(workspace_id, 0) + 1
        if taken[workspace_id] <= _MOST_PER_WORKSPACE:  # the rest come first in the next pass
            due.append(dataset_id)
    return due


async def _check_datasets(cadence: str, before: datetime) -> dict[str, int]:
    from app.database.session import AsyncSessionLocal

    counts = {"datasets_scanned": 0, "insights_created": 0, "failed": 0}
    # One pass at a time. The second one then finds that nothing is due any more.
    async with insights_service._one_job:
        for dataset_id in await _due_datasets(cadence, before):
            # One session each, so a source that is down cannot spoil the rest. The loading itself
            # waits its turn behind whatever people are doing, see utils/heavy.py.
            async with one_scan(dataset_id), AsyncSessionLocal() as db:
                found = await insights_service._check_one(db, dataset_id)
            if found is None:
                counts["failed"] += 1
            else:
                counts["insights_created"] += found
                counts["datasets_scanned"] += 1
    return counts


async def _delivery_waits(cadence: str, before: datetime) -> bool:
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        return bool(await db.scalar(
            select(DeliveryChannel.id).where(DeliveryChannel.active.is_(True), or_(
                DeliveryChannel.last_error.is_not(None),
                and_(DeliveryChannel.cadence == cadence, or_(
                    DeliveryChannel.last_checked_at.is_(None), DeliveryChannel.last_checked_at < before,
                )),
            )).limit(1)
        ))


async def run_insights_for_cadence_impl(cadence: str, *, early: timedelta | None = None) -> dict[str, int]:
    """Do what is due. `early` is how long before its time something may be done again."""
    before = datetime.now(UTC) - PERIODS[cadence] + (_FROM_OUTSIDE[cadence] if early is None else early)
    counts = await _check_datasets(cadence, before)
    # After the scan, so what goes out includes what was just found. `deliver_due` looks at each
    # delivery's own times, but allows a day of 20 hours: asked every hour, it would creep into the night.
    sent = await deliver_due(cadence) if early is None or await _delivery_waits(cadence, before) else {}
    done = {name: n for name, n in (counts | sent).items() if n}
    if done:
        logger.info("Schedule, %s: %s", cadence, done)
    return counts | sent
