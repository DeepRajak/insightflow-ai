"""The scheduled jobs. A scheduler outside starts them with a signed request."""
from __future__ import annotations

import hashlib
import hmac
import logging
import time

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/cron", include_in_schema=False)

_ALLOWED_CADENCES = frozenset(("hourly", "daily", "weekly"))
# The caller signs before the request leaves, and a sleeping server takes a minute or more to
# answer it. A signature works once per cadence, so the long window cannot be used to repeat a job.
_MAX_AGE = 600
_MAX_CLOCK_SKEW = 90

_running: set[str] = set()
_last_accepted: dict[str, int] = {}


def _verify(received: str, cadence: str, timestamp: str) -> bool:
    payload = f"{cadence}:{timestamp}".encode()
    expected = hmac.new(
        settings.CRON_HMAC_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest((received or "").encode(), expected.encode())


async def _run(cadence: str) -> None:
    from app.workers.insights_worker import run_insights_for_cadence_impl

    try:
        await run_insights_for_cadence_impl(cadence)
    finally:
        _running.discard(cadence)


@router.post("/insights/{cadence}")
async def insights_cron(
    cadence: str,
    bg: BackgroundTasks,
    x_cron_signature: str | None = Header(default=None),
    x_cron_timestamp: str | None = Header(default=None),
) -> dict:
    if cadence not in _ALLOWED_CADENCES:
        raise HTTPException(404, "Unknown cadence")

    if not x_cron_timestamp:
        raise HTTPException(401, "Missing X-Cron-Timestamp header")

    try:
        ts = int(x_cron_timestamp)
    except ValueError as exc:
        raise HTTPException(401, "Invalid timestamp") from exc

    if not -_MAX_CLOCK_SKEW <= time.time() - ts <= _MAX_AGE:
        raise HTTPException(401, "Timestamp out of acceptable window")

    if not _verify(x_cron_signature or "", cadence, x_cron_timestamp):
        raise HTTPException(401, "Invalid HMAC signature")

    if cadence in _running or ts <= _last_accepted.get(cadence, 0):
        # A retry after a lost answer, or the last run is still going. Neither needs a second one.
        return {"status": "already_queued", "cadence": cadence}
    _running.add(cadence)
    _last_accepted[cadence] = ts
    bg.add_task(_run, cadence)
    logger.info("Insights cron queued for cadence=%s", cadence)
    return {"status": "queued", "cadence": cadence}
