"""FastAPI entrypoint."""
from __future__ import annotations

import logging
from contextlib import asynccontextmanager

import sentry_sdk
from fastapi import FastAPI
from fastapi.middleware.cors import CORSMiddleware
from slowapi.errors import RateLimitExceeded

from app.api.router import api_router, public_router
from app.config import settings
from app.database.session import engine
from app.middleware.rate_limit import limiter, rate_limit_handler

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


@asynccontextmanager
async def lifespan(app: FastAPI):
    if settings.SENTRY_DSN:
        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            environment=settings.ENVIRONMENT,
            traces_sample_rate=0.1,
        )
        logger.info("Sentry initialized")

    logger.info(
        "InsightFlow AI starting — profile=%s, env=%s, llm=%s",
        settings.DEPLOYMENT_PROFILE,
        settings.ENVIRONMENT,
        settings.LLM_DEFAULT_PROVIDER,
    )
    yield
    await engine.dispose()
    logger.info("InsightFlow AI shutdown complete")


app = FastAPI(
    title="InsightFlow AI",
    version="0.1.0",
    description="AI-powered data analytics platform",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_handler)

_cors_origins = [settings.FRONTEND_URL]
if settings.ENVIRONMENT == "development":
    _cors_origins += ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["X-Request-ID"],
)

app.include_router(api_router)
app.include_router(public_router)


@app.get("/health", tags=["meta"])
async def health() -> dict:
    """Liveness + readiness check."""
    from sqlalchemy import text

    db_ok = False
    redis_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        logger.warning("Health: DB check failed: %s", exc)

    try:
        import redis.asyncio as redis_lib

        r = redis_lib.from_url(settings.REDIS_URL)
        await r.ping()
        await r.aclose()
        redis_ok = True
    except Exception as exc:
        logger.warning("Health: Redis check failed: %s", exc)

    overall = "ok" if (db_ok and redis_ok) else "degraded"
    return {
        "status": overall,
        "db": "ok" if db_ok else "fail",
        "redis": "ok" if redis_ok else "fail",
        "profile": settings.DEPLOYMENT_PROFILE,
        "version": "0.1.0",
    }
