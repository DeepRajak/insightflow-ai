"""FastAPI entrypoint."""
from __future__ import annotations

import asyncio
import hmac
import logging
import time
from contextlib import asynccontextmanager

from fastapi import FastAPI, HTTPException, Request
from fastapi.exceptions import RequestValidationError
from fastapi.middleware.cors import CORSMiddleware
from fastapi.responses import FileResponse, JSONResponse
from slowapi.errors import RateLimitExceeded
from sqlalchemy import Connection, MetaData, inspect, text
from sqlalchemy.exc import DBAPIError

from app.api.router import api_router, public_router
from app.config import settings
from app.database.session import IS_SQLITE, AsyncSessionLocal, engine
from app.middleware.edge import BodyLimit, SecurityHeaders
from app.middleware.rate_limit import VisitorLimit, limiter, rate_limit_handler
from app.services import storage_service
from app.services.recovery import close_interrupted
from app.utils.token_blocklist import redis_client

logging.basicConfig(
    level=logging.INFO,
    format="%(asctime)s [%(levelname)s] %(name)s: %(message)s",
)
logger = logging.getLogger(__name__)


def _add_new_columns(conn: Connection, metadata: MetaData) -> None:
    """`create_all` skips tables that exist, so a local file from last week lacks this week's columns."""
    there = inspect(conn)
    for table in metadata.sorted_tables:
        have = {c["name"] for c in there.get_columns(table.name)}
        for column in table.columns:
            if column.name not in have and column.nullable:
                kind = column.type.compile(conn.dialect)
                conn.execute(text(f'ALTER TABLE "{table.name}" ADD COLUMN "{column.name}" {kind}'))
                logger.info("Local database: added %s.%s", table.name, column.name)


def _check_settings() -> None:
    if settings.ENVIRONMENT != "production":
        return
    unsafe = settings.unsafe_secrets()
    if unsafe:
        raise RuntimeError(
            f"Not starting: {', '.join(unsafe)} still has the value from the repository, which anyone "
            "can read. Set your own, for example from `openssl rand -hex 32`."
        )
    if not settings.CLIENT_IP_HEADER:
        logger.warning(
            "CLIENT_IP_HEADER is not set. Behind a proxy, all signed-out visitors share one rate limit."
        )


@asynccontextmanager
async def lifespan(app: FastAPI):
    _check_settings()
    if settings.SENTRY_DSN:
        import sentry_sdk  # 0.7 s to load, so only when it is used

        sentry_sdk.init(
            dsn=settings.SENTRY_DSN,
            environment=settings.ENVIRONMENT,
            traces_sample_rate=0.1,
            # Passwords and people's data stay here. Local variables of a failing call can hold both.
            max_request_body_size="never",
            include_local_variables=False,
        )
        logger.info("Sentry initialized")

    logger.info(
        "InsightFlow AI starting — profile=%s, env=%s, llm=%s",
        settings.DEPLOYMENT_PROFILE,
        settings.ENVIRONMENT,
        settings.LLM_DEFAULT_PROVIDER,
    )
    if IS_SQLITE and settings.ENVIRONMENT == "development":
        # Local demo mode: no Postgres and no migrations, just create the tables.
        from app import models

        async with engine.begin() as conn:
            await conn.run_sync(models.Base.metadata.create_all)
            await conn.run_sync(_add_new_columns, models.Base.metadata)
    try:
        async with AsyncSessionLocal() as db:
            await close_interrupted(db)
    except Exception as exc:  # a database that is still waking up must not keep the server down
        logger.warning("Could not close interrupted work: %s", exc)
    from app.workers import scheduler

    async with scheduler.running():
        yield
    await engine.dispose()
    logger.info("InsightFlow AI shutdown complete")


app = FastAPI(
    title="InsightFlow AI",
    version="0.1.0",
    description="Finds what changed in your data, tests it, and links every figure to its query",
    lifespan=lifespan,
)

app.state.limiter = limiter
app.add_exception_handler(RateLimitExceeded, rate_limit_handler)


@app.exception_handler(RequestValidationError)
async def invalid_request(request: Request, exc: RequestValidationError) -> JSONResponse:
    """FastAPI's own answer repeats what was sent, and that can be a password."""
    detail = [{"type": e["type"], "loc": e["loc"], "msg": e["msg"]} for e in exc.errors()]
    return JSONResponse({"detail": detail}, status_code=422)


@app.exception_handler(DBAPIError)
async def refused_by_database(request: Request, exc: DBAPIError) -> JSONResponse:
    """Postgres refuses text that is too long for its column, and the character zero. SQLite takes both."""
    if not str(getattr(exc.orig, "sqlstate", None) or "").startswith("22"):
        raise exc
    logger.warning("The database refused a value in %s %s", request.method, request.url.path)
    return JSONResponse(
        {"detail": "Part of this cannot be saved. Shorten it, or remove unusual characters, then try again."}, status_code=422
    )


# The last one added runs first. CORS has to, or a browser cannot read a refusal from the others.
app.add_middleware(BodyLimit)
app.add_middleware(VisitorLimit)
app.add_middleware(SecurityHeaders)

_cors_origins = [settings.FRONTEND_URL.rstrip("/")]
if settings.ENVIRONMENT == "development":
    _cors_origins += ["http://localhost:3000", "http://127.0.0.1:3000"]

app.add_middleware(
    CORSMiddleware,
    allow_origins=_cors_origins,
    allow_credentials=True,
    allow_methods=["GET", "POST", "PUT", "DELETE", "OPTIONS", "PATCH"],
    allow_headers=["*"],
    expose_headers=["Retry-After"],
)

app.include_router(api_router)
app.include_router(public_router)

if settings.STORAGE_BACKEND == "local":

    @app.get("/local-files/{key:path}", include_in_schema=False)
    async def local_file(key: str, expires: int, sig: str, name: str = "") -> FileResponse:
        """Development stand-in for a presigned storage link. With a name, the browser saves the file."""
        expected = storage_service.sign_local(key, expires, name)
        if expires < time.time() or not hmac.compare_digest(sig.encode(), expected.encode()):
            raise HTTPException(403, "This link has expired")
        path = storage_service.local_path(key)
        if not path.is_file():
            raise HTTPException(404, "File not found")
        return FileResponse(path, filename=name) if name else FileResponse(path)


@app.get("/health/live", tags=["meta"])
async def live() -> dict[str, str]:
    """Pages call this to wake the server. It asks nothing of the database, which may sleep on."""
    return {"status": "ok"}


_HEALTH_KEPT_S = 30
_health: tuple[float, dict] | None = None  # until when it holds, and the answer
_checking = asyncio.Lock()


@app.get("/health", tags=["meta"])
async def health() -> dict:
    """Liveness + readiness check. Anyone can call it, so the database and Redis are asked once in 30 seconds."""
    global _health
    async with _checking:
        if _health is None or _health[0] < time.monotonic():
            answer = await _check_health()
            _health = (time.monotonic() + _HEALTH_KEPT_S, answer)
        return _health[1]


async def _check_health() -> dict:
    db_ok = False
    redis_ok = False
    try:
        async with engine.connect() as conn:
            await conn.execute(text("SELECT 1"))
        db_ok = True
    except Exception as exc:
        logger.warning("Health: DB check failed: %s", exc)

    try:
        if client := redis_client():
            await client.ping()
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
