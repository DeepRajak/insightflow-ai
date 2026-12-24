"""Which refresh tokens were used, and which sessions were signed out.

This process keeps its own list, and that alone is enough until it restarts. Redis keeps a
copy for afterwards. When Redis does not answer, the list here still works, so nobody is
kept from signing in or out.
"""
from __future__ import annotations

import asyncio
import logging
import time
from typing import Any

import redis.asyncio as redis_lib

from app.config import settings

logger = logging.getLogger(__name__)

GRACE_SECONDS = 30  # two tabs, or a retry after a lost answer, may send the same token
_USED, _ENDED = "tokenused:", "tokenblock:"
_IN_MEMORY = settings.REDIS_URL.startswith("memory://")
_TIMEOUT = 2  # seconds
_MOST = 20_000  # about 6 MB

_seen: dict[str, tuple[int, int]] = {}  # key -> (when it was noted, when it may be forgotten)
_redis: redis_lib.Redis | None = None


def redis_client() -> redis_lib.Redis | None:
    """One shared client with short timeouts. None when the server runs without Redis."""
    global _redis
    if _IN_MEMORY:
        return None
    if _redis is None:
        _redis = redis_lib.from_url(
            settings.REDIS_URL, decode_responses=True,
            socket_connect_timeout=_TIMEOUT, socket_timeout=_TIMEOUT,
        )
    return _redis


async def _ask_redis(*commands: tuple[Any, ...]) -> list[Any] | None:
    """Send these in one trip. None when Redis is not used or does not answer in time."""
    client = redis_client()
    if client is None:
        return None
    try:
        async with asyncio.timeout(_TIMEOUT):
            pipe = client.pipeline(transaction=False)
            for command in commands:
                pipe.execute_command(*command)
            return await pipe.execute()
    except Exception as exc:
        logger.warning("Redis did not answer, using this server's own list: %s", type(exc).__name__)
        return None


def _note(key: str, now: int, expires_at: int) -> int:
    """Note a key once. Returns when it was first noted."""
    if key not in _seen and len(_seen) >= _MOST:
        _make_room(now)
    return _seen.setdefault(key, (now, expires_at))[0]


def _make_room(now: int) -> None:
    """Forget what has expired, and if that is not a tenth, the oldest. Sign-outs are kept longest."""
    for old in [k for k, (_, until) in _seen.items() if until <= now]:
        del _seen[old]
    extra = len(_seen) - _MOST * 9 // 10
    if extra > 0:
        for old in sorted(_seen, key=lambda k: k.startswith(_ENDED))[:extra]:
            del _seen[old]


async def end_session(session_id: str) -> None:
    """Remembered for a full refresh lifetime: the session may hold a newer token than the one sent."""
    now, lifetime = int(time.time()), settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS * 86_400
    _note(_ENDED + session_id, now, now + lifetime)
    await _ask_redis(("SET", _ENDED + session_id, "1", "EX", lifetime))


async def spend(session_id: str, token_id: str, expires_at: int) -> bool:
    """Use a refresh token. False when its session is over, or it was used a while ago.

    A token that turns up again later may have been copied, so that ends the session.
    """
    now = int(time.time())
    if _ENDED + session_id in _seen:
        return False
    first = _note(_USED + token_id, now, expires_at)
    answer = await _ask_redis(
        ("EXISTS", _ENDED + session_id),
        ("SET", _USED + token_id, now, "EX", max(1, expires_at - now), "NX"),
        ("GET", _USED + token_id),
    )
    if answer:
        ended, _, stored = answer
        if ended:
            return False
        first = min(first, int(stored or now))
    if now - first > GRACE_SECONDS:
        await end_session(session_id)
        return False
    return True
