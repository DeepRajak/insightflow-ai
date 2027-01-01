"""How many AI calls may be made: per minute for everyone, per day for a workspace and for the app.

Every call passes through `spend`, whatever it is for, because the provider counts them all.
The count is kept in Redis, so a restart does not hand out the day again. Without Redis it is
kept in memory, and the stored questions, investigations and document checks of the day are the
least it can be.
"""
from __future__ import annotations

import asyncio
import contextlib
import contextvars
import logging
import time
import uuid
from collections import Counter, OrderedDict, deque
from collections.abc import Iterator
from datetime import UTC, datetime, timedelta

import redis.asyncio as redis_lib
from sqlalchemy import func, select
from sqlalchemy.exc import SQLAlchemyError
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.investigation import Investigation
from app.models.query import Query
from app.models.user import User, Workspace
from app.services.ai.base import AIBusy
from app.services.auth_service import address_confirmed

logger = logging.getLogger(__name__)

USED_UP = "This workspace has used its AI calls for today. SQL, dashboards and investigations still work."
APP_USED_UP = "InsightFlow has used its AI calls for today. SQL, dashboards and investigations still work."
FEW_USED_UP = (
    "This workspace has used its {few} AI calls for today. A demo, or an account whose email address is not "
    "confirmed, gets {few} a day. Others get {many}. SQL, dashboards and investigations still work."
)
SHARE_USED_UP = (
    "Demos and accounts without a confirmed email address have used the AI calls they share for today. "
    "SQL, dashboards and investigations still work."
)


class UsedUp(AIBusy):
    """The day's allowance is gone. The message is safe to show."""


# ── Per minute ────────────────────────────────────────────────────────

# Kept free for people who are waiting for an answer, so a long document check cannot take every slot.
_FOR_PEOPLE = 3
_recent: dict[str, deque[float]] = {}


async def slot(model: str, *, patience: float, waiting: bool) -> None:
    """Take one of the model's calls for this minute, or wait for one. Raises AIBusy.

    `waiting` is True when a person is looking at the screen. The server runs as one process,
    so this is the whole project's allowance.
    """
    limit = settings.AI_CALLS_PER_MINUTE
    if limit <= 0:
        return
    allowed = limit if waiting else max(1, limit - _FOR_PEOPLE)
    calls = _recent.setdefault(model, deque())
    give_up = time.monotonic() + patience
    while True:
        now = time.monotonic()
        while calls and calls[0] <= now - 60:
            calls.popleft()
        if len(calls) < allowed:
            calls.append(now)
            return
        free_at = calls[-allowed] + 60
        if free_at > give_up:
            raise AIBusy
        await asyncio.sleep(free_at - now + 0.01)


# ── Per day ───────────────────────────────────────────────────────────

_workspace: contextvars.ContextVar[uuid.UUID | None] = contextvars.ContextVar("ai_workspace", default=None)
_switched_off: contextvars.ContextVar[bool] = contextvars.ContextVar("ai_switched_off", default=False)
_memory: Counter[str] = Counter()
_redis: tuple[asyncio.AbstractEventLoop, redis_lib.Redis] | None = None
_redis_down_until = 0.0


def charge_to(workspace_id: uuid.UUID) -> None:
    """Whose allowance the AI calls that follow count towards, in this request or job."""
    _workspace.set(workspace_id)


@contextlib.contextmanager
def without_ai() -> Iterator[None]:
    """Inside this, every AI call is refused before it is made, and the wording by rules is used."""
    before = _switched_off.set(True)
    try:
        yield
    finally:
        _switched_off.reset(before)


# ── Whose address is confirmed ────────────────────────────────────────

# Asked before every call, and the database can be far away. Short, because it ends when someone
# confirms their address.
_REMEMBER_S = 120
_confirmed: OrderedDict[uuid.UUID, tuple[bool, float]] = OrderedDict()


async def _owner_confirmed(workspace_id: uuid.UUID, db: AsyncSession | None = None) -> bool:
    known = _confirmed.get(workspace_id)
    if known and known[1] > time.monotonic():
        return known[0]
    if db is None:
        from app.database.session import AsyncSessionLocal

        try:
            async with AsyncSessionLocal() as own:
                return await _owner_confirmed(workspace_id, own)
        except (SQLAlchemyError, OSError) as exc:
            # The workspace's own count still holds. Without a database there is little to ask about anyway.
            logger.warning("Could not look up whose AI calls these are: %s", type(exc).__name__)
            return True
    owner = await db.scalar(
        select(User).join(Workspace, Workspace.owner_id == User.id).where(Workspace.id == workspace_id)
    )
    if owner is None:
        return True
    confirmed = address_confirmed(owner)
    _confirmed[workspace_id] = confirmed, time.monotonic() + _REMEMBER_S
    while len(_confirmed) > 1000:
        _confirmed.popitem(last=False)
    return confirmed


def _ceiling(confirmed: bool) -> int:
    full = settings.WORKSPACE_DAILY_AI_CEILING
    return full if confirmed else min(settings.UNCONFIRMED_DAILY_AI_CEILING, full)


async def ceiling(db: AsyncSession, workspace_id: uuid.UUID) -> int:
    """How many calls this workspace gets in a day."""
    return _ceiling(await _owner_confirmed(workspace_id, db))


# ── The counts ────────────────────────────────────────────────────────


def _key(who: uuid.UUID | str) -> str:
    return f"ai:{datetime.now(UTC):%Y-%m-%d}:{who}"


def resets_at() -> datetime:
    return datetime.now(UTC).replace(hour=0, minute=0, second=0, microsecond=0) + timedelta(days=1)


async def _shared(keys: list[str], *, add: int) -> list[int] | None:
    """The counts in Redis, after adding to them. None when there is no Redis to ask."""
    global _redis, _redis_down_until
    if settings.REDIS_URL.startswith("memory://") or time.monotonic() < _redis_down_until:
        return None
    loop = asyncio.get_running_loop()
    try:
        if _redis is None or _redis[0] is not loop:
            _redis = loop, redis_lib.from_url(
                settings.REDIS_URL, decode_responses=True, socket_timeout=2, socket_connect_timeout=2
            )
        async with _redis[1].pipeline(transaction=False) as pipe:
            for key in keys:
                if add:
                    pipe.incrby(key, add)
                    pipe.expire(key, 2 * 24 * 3600)
                else:
                    pipe.get(key)
            found = await pipe.execute()
    except (redis_lib.RedisError, OSError) as exc:
        logger.warning("Counting AI calls in memory, Redis is not answering: %s", type(exc).__name__)
        _redis_down_until = time.monotonic() + 60
        return None
    return [int(v or 0) for v in (found[::2] if add else found)]


async def _count(key: str, add: int) -> int:
    _memory[key] += add
    shared = await _shared([key], add=add)
    return shared[0] if shared else _memory[key]


async def spend() -> list[str]:
    """Count one call, before it is made. Raises UsedUp when the day's allowance is gone.

    The workspace comes first: one that has used its own share must not use up everyone's.
    Pass what this returns to `give_back` if the call is not made after all.
    """
    if _switched_off.get():
        raise UsedUp
    workspace = _workspace.get()
    limits = [(_key("app"), settings.APP_DAILY_AI_CEILING, APP_USED_UP)]
    if workspace:
        confirmed = await _owner_confirmed(workspace)
        own = _ceiling(confirmed)
        if confirmed:
            limits.insert(0, (_key(workspace), own, USED_UP))
        else:
            share = int(settings.APP_DAILY_AI_CEILING * settings.UNCONFIRMED_SHARE)
            limits[:0] = [
                (_key(workspace), own, FEW_USED_UP.format(few=own, many=settings.WORKSPACE_DAILY_AI_CEILING)),
                (_key("unconfirmed"), share, SHARE_USED_UP),
            ]
    counted: list[str] = []
    for key, limit, message in limits:
        counted.append(key)
        if await _count(key, 1) > limit:
            await give_back(counted)
            if message == SHARE_USED_UP and await _count(_key("app"), 0) >= settings.APP_DAILY_AI_CEILING:
                message = APP_USED_UP  # nobody has any left, so their address is not the reason
            raise UsedUp(message)
    return counted


async def give_back(counted: list[str]) -> None:
    """Only for a call that never reached a model: the provider counts all the others."""
    for key in counted:
        await _count(key, -1)


async def _stored_today(db: AsyncSession, workspace_id: uuid.UUID) -> int:
    since = resets_at() - timedelta(days=1)
    asked = await db.scalar(
        select(func.count(Query.id)).join(Dataset, Dataset.id == Query.dataset_id).where(
            Dataset.workspace_id == workspace_id, Query.type == "ai", Query.tokens_in > 0, Query.created_at >= since
        )
    )
    others = [
        await db.scalar(select(func.count(row.id)).where(row.workspace_id == workspace_id, row.created_at >= since))
        for row in (Investigation, DocumentCheck)
    ]
    return sum(int(n or 0) for n in (asked, *others))


async def used_today(db: AsyncSession, workspace_id: uuid.UUID) -> int:
    key = _key(workspace_id)
    shared = await _shared([key], add=0)
    return shared[0] if shared else max(_memory[key], await _stored_today(db, workspace_id))


async def has_budget(db: AsyncSession, workspace_id: uuid.UUID) -> bool:
    return await used_today(db, workspace_id) < await ceiling(db, workspace_id)


def reset() -> None:
    """Forget the counts kept in memory. For tests."""
    _memory.clear()
    _recent.clear()
    _confirmed.clear()
