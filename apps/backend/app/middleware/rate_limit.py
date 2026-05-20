"""Rate limiting via slowapi (Redis-backed).

Per-route limits:
  - auth endpoints:       10 requests/minute per IP
  - AI queries:           60 requests/minute per user (falls back to IP if unauth)
  - SQL queries:         120 requests/minute per user

Default app-wide limit applied as a safety net: 300/min per IP.
"""
from __future__ import annotations

import logging

from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from slowapi.util import get_remote_address
from starlette.requests import Request
from starlette.responses import JSONResponse

from app.config import settings

logger = logging.getLogger(__name__)


def _key_func(request: Request) -> str:
    """Use the authenticated user id when available, fall back to remote IP."""
    user = getattr(request.state, "user", None)
    if user is not None:
        return f"user:{user.id}"
    return get_remote_address(request)


limiter = Limiter(
    key_func=_key_func,
    storage_uri=settings.REDIS_URL,
    default_limits=["300/minute"],
)


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    detail = f"Rate limit exceeded: {exc.detail}"
    logger.warning("Rate limit hit: %s on %s", request.client.host if request.client else "?", request.url.path)
    return JSONResponse(
        status_code=429,
        content={"detail": detail, "code": "RATE_LIMITED"},
        headers={"Retry-After": "60"},
    )
