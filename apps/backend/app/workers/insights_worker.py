"""Insights worker — called from the GitHub Actions cron webhook (Profile B)."""
from __future__ import annotations

import logging

from app.services.insights_service import run_for_cadence

logger = logging.getLogger(__name__)


async def run_insights_for_cadence_impl(cadence: str) -> dict[str, int]:
    logger.info("Insights cron starting for cadence=%s", cadence)
    counts = await run_for_cadence(cadence)
    logger.info(
        "Insights cron done: cadence=%s, datasets=%s, insights=%s",
        cadence, counts["datasets_scanned"], counts["insights_created"],
    )
    return counts
