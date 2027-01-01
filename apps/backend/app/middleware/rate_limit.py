"""Rate limits, counted in this process.

The counts live in memory and not in Redis. The server runs as one process, a count is
worth a minute or a few, and asking Redis would add a network trip that blocks every other
request, or an error for everyone when Redis is down. With several workers
(WEB_CONCURRENCY) each one counts for itself, so the limits grow with their number.

Per-route limits are set with @limiter.limit on the route itself. Files that use it
must not have `from __future__ import annotations`: the decorator hides the types from
FastAPI, which then reads the request body as a query parameter and answers 422. There is also a
daily ceiling on AI calls per workspace, see services/ai/budget.py.
"""
from __future__ import annotations

import ipaddress
import logging
import math
import time
from collections import OrderedDict

from fastapi import HTTPException
from limits import RateLimitItem, parse
from slowapi import Limiter
from slowapi.errors import RateLimitExceeded
from starlette.requests import Request
from starlette.responses import JSONResponse
from starlette.types import ASGIApp, Receive, Scope, Send

from app.config import settings
from app.utils.jwt import bearer_token, read_token

logger = logging.getLogger(__name__)

EVERYTHING = parse("300/minute")  # one visitor, all routes together
SIGN_INS_PER_ACCOUNT = parse("10/5 minutes")
RESETS_PER_ACCOUNT = parse("3/15 minutes")


def client_address(request: Request) -> str:
    """The visitor's address, from CLIENT_IP_HEADER when the proxy in front sets one."""
    direct = request.client.host if request.client else "unknown"
    told = request.headers.get(settings.CLIENT_IP_HEADER, "") if settings.CLIENT_IP_HEADER else ""
    for candidate in (told.rsplit(",", 1)[-1].strip(), direct):  # the last one is the proxy's own entry
        try:
            address = ipaddress.ip_address(candidate)
        except ValueError:
            continue
        # One home or server usually has a whole /64 of IPv6 addresses to pick from.
        return str(ipaddress.ip_network((address, 64), strict=False)) if address.version == 6 else str(address)
    return direct


def visitor(request: Request) -> str:
    """One bucket per person when signed in, else per address.

    The token has to be one we signed. Counting any text sent as a token would hand out a
    new bucket for every made-up value.
    """
    payload = read_token(bearer_token(request.headers.get("authorization")) or "", "access")
    return f"user:{payload['sub']}" if payload else client_address(request)


# By route and not by address of the page, so /s/{slug} is one limit and not one per slug tried.
limiter = Limiter(key_func=visitor, storage_uri="memory://", key_style="endpoint")


def _too_many(item: RateLimitItem, *key: str) -> tuple[str, dict[str, str]]:
    seconds = max(1, math.ceil(limiter.limiter.get_window_stats(item, *key).reset_time - time.time()))
    wait = f"{seconds} seconds" if seconds < 100 else f"{math.ceil(seconds / 60)} minutes"
    if seconds == 1:
        wait = "a second"
    return f"That was a lot in a short time. Wait {wait} and try again.", {"Retry-After": str(seconds)}


async def rate_limit_handler(request: Request, exc: RateLimitExceeded) -> JSONResponse:
    item, key = request.state.view_rate_limit
    detail, headers = _too_many(item, *key)
    # The route and not the address asked for, which can hold the secret of an invite.
    logger.warning("Rate limit hit on %s", getattr(request.scope.get("route"), "path", "?"))
    return JSONResponse({"detail": detail}, status_code=429, headers=headers)


class VisitorLimit:
    """EVERYTHING, for every route. slowapi's own middleware breaks answers sent in several parts.

    Only the address that wakes the server is left out. It asks nothing of the database.
    """

    def __init__(self, app: ASGIApp) -> None:
        self.app = app

    async def __call__(self, scope: Scope, receive: Receive, send: Send) -> None:
        if scope["type"] == "http" and limiter.enabled and scope["path"] != "/health/live":
            key = ("everything", visitor(Request(scope)))
            if not limiter.limiter.hit(EVERYTHING, *key):
                detail, headers = _too_many(EVERYTHING, *key)
                logger.warning("Rate limit hit across all routes")
                await JSONResponse({"detail": detail}, status_code=429, headers=headers)(scope, receive, send)
                return
        await self.app(scope, receive, send)


# ── Attempts on one account ───────────────────────────────────────────

_known: OrderedDict[tuple[str, str], None] = OrderedDict()  # (email, address) that signed in before
_KNOWN_MAX = 5000


def _count(email: str, item: RateLimitItem) -> None:
    """Attempts on one account are counted together, whatever address they come from."""
    key = (str(item), email)
    if limiter.enabled and not limiter.limiter.hit(item, *key):
        detail, headers = _too_many(item, *key)
        logger.warning("Too many attempts on one account")
        raise HTTPException(429, detail, headers)


def count_sign_in(request: Request, email: str) -> None:
    """An address this account has signed in from before is let through, so someone guessing
    from many places cannot keep the owner out. Its own limit by address still applies.
    """
    if (email, client_address(request)) not in _known:
        _count(email, SIGN_INS_PER_ACCOUNT)


def count_reset(email: str) -> None:
    _count(email, RESETS_PER_ACCOUNT)


def remember_address(request: Request, email: str) -> None:
    if settings.ENVIRONMENT == "production" and not settings.CLIENT_IP_HEADER:
        return  # everybody seems to come from the proxy, and that can be a public address
    address = client_address(request)
    try:
        shared = ipaddress.ip_network(address).is_private
    except ValueError:
        shared = True
    if shared:
        return  # a proxy in front of everybody, or this machine: it says nothing about who this is
    _known[email, address] = None
    _known.move_to_end((email, address))
    while len(_known) > _KNOWN_MAX:
        _known.popitem(last=False)


def reset_counts() -> None:
    """For tests: they all come from one address."""
    limiter.reset()
    _known.clear()
