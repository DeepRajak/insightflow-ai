"""Aggregates every sub-router under a single /api prefix."""
from fastapi import APIRouter

from app.api import (
    accuracy,
    api_keys,
    auth,
    dashboards,
    datasets,
    delivery,
    documents,
    goals,
    insights,
    internal_cron,
    investigations,
    mcp,
    metrics,
    queries,
    reports,
    team,
)
from app.config import settings

api_router = APIRouter(prefix="/api")
api_router.include_router(auth.router, prefix="/auth", tags=["auth"])
api_router.include_router(datasets.router, prefix="/sources", tags=["datasets"])
api_router.include_router(queries.router, prefix="/queries", tags=["queries"])
api_router.include_router(metrics.router, tags=["metrics"])
api_router.include_router(insights.router)
api_router.include_router(investigations.router)
api_router.include_router(api_keys.router)
api_router.include_router(mcp.router)
api_router.include_router(dashboards.router)
api_router.include_router(reports.router)
api_router.include_router(team.router)
api_router.include_router(goals.router)
api_router.include_router(delivery.router)
api_router.include_router(documents.router)
api_router.include_router(accuracy.router)

if settings.SCHEDULER_MODE == "github_actions":
    api_router.include_router(internal_cron.router, tags=["internal"])

# Public router (no /api prefix, no auth) — mounted at app level in main.py
public_router = APIRouter()
public_router.include_router(dashboards.public_router)
public_router.include_router(investigations.public_router)
