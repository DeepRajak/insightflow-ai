"""HMAC-protected webhook endpoints called by GitHub Actions cron (Profile B).

The Insights Agent itself is a Phase 5B deliverable; this stub accepts the call
and acknowledges so the workflow + auth wiring can be tested end-to-end.
"""
from __future__ import annotations

import hashlib
import hmac
import logging

from fastapi import APIRouter, BackgroundTasks, Header, HTTPException

from app.config import settings

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/internal/cron", include_in_schema=False)


def _verify(received: str, payload: bytes) -> bool:
    expected = hmac.new(
        settings.CRON_HMAC_SECRET.encode(), payload, hashlib.sha256
    ).hexdigest()
    return hmac.compare_digest(received or "", expected)


@router.post("/insights/{cadence}")
async def insights_cron(
    cadence: str,
    bg: BackgroundTasks,
    x_cron_signature: str | None = Header(default=None),
) -> dict:
    if cadence not in ("hourly", "daily", "weekly"):
        raise HTTPException(404, "Unknown cadence")
    if not _verify(x_cron_signature or "", cadence.encode()):
        raise HTTPException(401, "Invalid HMAC signature")

    from app.workers.insights_worker import run_insights_for_cadence_impl
    bg.add_task(run_insights_for_cadence_impl, cadence)
    logger.info("Insights cron queued for cadence=%s", cadence)
    return {"status": "queued", "cadence": cadence}
