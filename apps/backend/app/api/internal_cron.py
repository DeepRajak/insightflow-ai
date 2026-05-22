"""HMAC-protected webhook endpoints called by GitHub Actions cron (Profile B)."""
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
# Accept timestamps within ±90 seconds of now to tolerate clock skew.
_TIMESTAMP_TOLERANCE = 90


def _verify(received: str, cadence: str, timestamp: str) -> bool:
    payload = f"{cadence}:{timestamp}".encode()
    expected = hmac.new(
        settings.CRON_HMAC_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(received or "", expected)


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
    except ValueError:
        raise HTTPException(401, "Invalid timestamp")

    if abs(time.time() - ts) > _TIMESTAMP_TOLERANCE:
        raise HTTPException(401, "Timestamp out of acceptable window")

    if not _verify(x_cron_signature or "", cadence, x_cron_timestamp):
        raise HTTPException(401, "Invalid HMAC signature")

    from app.workers.insights_worker import run_insights_for_cadence_impl
    bg.add_task(run_insights_for_cadence_impl, cadence)
    logger.info("Insights cron queued for cadence=%s", cadence)
    return {"status": "queued", "cadence": cadence}
