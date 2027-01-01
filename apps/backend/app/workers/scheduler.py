"""The server's own clock, for as long as it is awake.

Nothing outside wakes the free server, so a source is read "once a day, the next time the site is in
use", and that is what the pages say. Every pass does what is due by the times in the database: see
`insights_worker`. Old demos are deleted here too.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
from datetime import timedelta

from app.config import settings
from app.services import guest_service
from app.workers import insights_worker

logger = logging.getLogger(__name__)

# Whoever woke the server is waiting for a page, and the processor is a tenth of one. The server sleeps
# after 15 quiet minutes, so there is always time for one pass.
FIRST_AFTER_S = 3 * 60
# Every pass wakes the database, whose free hours are counted. More often would use them up.
EVERY_S = 60 * 60
_EARLY = timedelta(minutes=10)  # a pass takes a while, and the next is due an hour after it started


async def one_pass() -> None:
    jobs = [("deleting old demos", guest_service.remove_ended, {})]
    for cadence in insights_worker.PERIODS:
        jobs.append((f"{cadence} checks", insights_worker.run_insights_for_cadence_impl, {"cadence": cadence, "early": _EARLY}))
    for name, job, arguments in jobs:
        try:
            await job(**arguments)
        except Exception:  # the next one, and the next pass, may still work
            logger.exception("The schedule could not finish: %s", name)


async def _run() -> None:
    clock = asyncio.get_running_loop()
    next_at = clock.time() + FIRST_AFTER_S
    while True:
        await asyncio.sleep(next_at - clock.time())
        next_at = clock.time() + EVERY_S
        await one_pass()
        next_at = max(next_at, clock.time() + 60)


@contextlib.asynccontextmanager
async def running():
    """Keeps the clock going inside the block. Does nothing where it is switched off, and in tests."""
    if not settings.IN_PROCESS_SCHEDULE or settings.ENVIRONMENT == "test":
        yield None
        return
    task = asyncio.create_task(_run(), name="schedule")
    try:
        yield task
    finally:
        task.cancel()
        with contextlib.suppress(asyncio.CancelledError):
            await task
