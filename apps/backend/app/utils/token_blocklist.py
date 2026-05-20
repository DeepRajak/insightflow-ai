"""Redis-backed JTI blocklist for refresh-token revocation.

On logout, the refresh token's jti (we use the token signature itself for simplicity)
is added to the blocklist with TTL = remaining token lifetime. The /refresh handler
checks the blocklist before issuing new tokens.
"""
from __future__ import annotations

import hashlib
import logging
from datetime import UTC, datetime

import redis.asyncio as redis_lib

from app.config import settings

logger = logging.getLogger(__name__)

_PREFIX = "tokenblock:"


def _client() -> redis_lib.Redis:
    return redis_lib.from_url(settings.REDIS_URL, decode_responses=True)


def _key(token: str) -> str:
    # Hash the token so we never store raw secrets in Redis.
    return _PREFIX + hashlib.sha256(token.encode()).hexdigest()


async def revoke(token: str, expires_at_epoch: int) -> None:
    ttl = max(1, expires_at_epoch - int(datetime.now(UTC).timestamp()))
    client = _client()
    try:
        await client.setex(_key(token), ttl, "1")
    finally:
        await client.aclose()


async def is_revoked(token: str) -> bool:
    client = _client()
    try:
        return bool(await client.exists(_key(token)))
    except Exception as exc:
        # If Redis is down we fail-open (allow); better UX than locking everyone out.
        logger.warning("Token blocklist check failed (fail-open): %s", exc)
        return False
    finally:
        await client.aclose()
