"""The demo: a temporary account that needs no sign-up, with the made-up shop in it.

A guest is an ordinary row in `users` with the provider "guest", no password, and an address that
cannot exist, because nobody may register a name under .invalid (RFC 2606). So nobody can sign in to
it, reset a password for it or reach it through Google. Its tokens are the only way in.
"""
from __future__ import annotations

import asyncio
import logging
import re
import time
import uuid
from collections.abc import Iterable
from datetime import UTC, datetime, timedelta

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession
from starlette.requests import Request

from app.config import settings
from app.models.dataset import Dataset
from app.models.user import User, Workspace
from app.services import account_service, audit, auth_service, sample_data, storage_service
from app.services.ai import budget
from app.services.auth_service import GUEST, EmailTaken, is_guest
from app.utils.security import hash_password
from app.workers import eda_worker

logger = logging.getLogger(__name__)

DOMAIN = "demo.insightflow.invalid"
WORKSPACE = "Demo"
IDLE = timedelta(minutes=30)  # a demo nobody has used for this long may make room for another
_REMOVED_AT_ONCE = 10  # each takes a few dozen statements. The rest wait for the next round.

ENDED = "This demo has ended and its data is deleted. Open a new one, or create an account."
FULL = "All demos are in use right now. Try again in half an hour, or create an account. It is free."


class DemosFull(Exception):
    """The message is safe to show."""


class DemoOver(Exception):
    """It was deleted, or turned into an account, meanwhile. The message is safe to show."""


# ── What a guest may not do ───────────────────────────────────────────

# What reaches other people or other systems, or outlives the demo. Here and not in each route, so one
# list says it all. `dependencies.get_current_user` asks, and every one of these routes goes through it.
_LINK = "Create an account to make a public link."
_SEND = "Create an account to have the Brief sent to you."
_DATABASE = "Create an account to connect a database."
_ADDRESS = "Create an account to connect a web address."
REFUSED = {
    ("POST", "/api/team/invites"): "Create an account to invite people.",
    ("POST", "/api/invites/{token}/accept"): "Create an account to join this workspace.",
    ("POST", "/api/api-keys"): "Create an account to make an API key.",
    ("POST", "/api/delivery"): _SEND,
    ("PUT", "/api/delivery/{channel_id}"): _SEND,
    ("POST", "/api/delivery/{channel_id}/test"): _SEND,
    ("POST", "/api/sources/database"): _DATABASE,
    ("POST", "/api/sources/database/test"): _DATABASE,
    ("POST", "/api/sources/api"): _ADDRESS,
    ("POST", "/api/sources/api/test"): _ADDRESS,
    ("POST", "/api/dashboards/{dashboard_id}/share"): _LINK,
    ("POST", "/api/investigations/{investigation_id}/share"): _LINK,
    ("PUT", "/api/auth/password"): "Create an account to choose a password.",
}
UPLOADS = (("POST", "/api/sources/upload"), ("POST", "/api/sources/{dataset_id}/replace"))


def _pattern(method: str, path: str) -> re.Pattern[str]:
    return re.compile(f"{method} " + re.sub(r"\{\w+\}", "[^/]+", path))


# Compared with the address that was asked for. What the framework calls the route is only part of it.
_REFUSED = [(_pattern(*route), text) for route, text in REFUSED.items()]
_UPLOADS = [_pattern(*route) for route in UPLOADS]


def refusal(request: Request) -> str | None:
    """Why a guest may not do this, as a sentence to show, or None."""
    asked = f"{request.method} {request.scope['path']}"
    if any(route.fullmatch(asked) for route in _UPLOADS):
        size = request.headers.get("content-length", "")
        # Browsers always say how much is coming. Without that, it does not count as small.
        if not size.isdecimal() or int(size) > settings.GUEST_UPLOAD_MB * 1024 * 1024:
            return (
                f"The demo takes files up to {settings.GUEST_UPLOAD_MB} MB. "
                f"Create an account to upload up to {settings.MAX_UPLOAD_MB} MB."
            )
    return next((text for route, text in _REFUSED if route.fullmatch(asked)), None)


# ── How long it lasts ─────────────────────────────────────────────────

# When each guest last asked for anything. In memory is enough: after a restart nobody has been here
# for a while, because the server only sleeps when it is not used.
_seen: dict[uuid.UUID, float] = {}
_leaving: set[uuid.UUID] = set()  # chosen to make room, and about to be deleted


def ends_at(user: User) -> datetime | None:
    if not is_guest(user):
        return None
    made = user.created_at if user.created_at.tzinfo else user.created_at.replace(tzinfo=UTC)
    return made + timedelta(hours=settings.GUEST_HOURS)


def is_over(user: User) -> bool:
    """Its time is up. It may still be in the database, until the next round of deleting."""
    end = ends_at(user)
    return end is not None and end <= datetime.now(UTC)


def note_visit(user: User) -> None:
    _seen[user.id] = time.monotonic()


def _may_go(user: User) -> bool:
    seen = _seen.get(user.id)
    if seen is not None and time.monotonic() - seen < IDLE.total_seconds():
        return False
    made = ends_at(user) - timedelta(hours=settings.GUEST_HOURS)
    return datetime.now(UTC) - made >= IDLE


# ── Opening one ───────────────────────────────────────────────────────

_one_at_a_time = asyncio.Lock()  # so that two requests at once cannot both take the last place


async def open_demo(db: AsyncSession) -> tuple[User, Dataset | None, list[uuid.UUID]]:
    """A new guest, the shop to load for them, and the demos that have to make room for it."""
    async with _one_at_a_time:
        living = [
            u for u in await db.scalars(select(User).where(User.provider == GUEST).order_by(User.created_at))
            if u.id not in _leaving
        ]
        make_room: list[uuid.UUID] = []
        if len(living) >= settings.MAX_GUESTS:
            idle = sorted((u for u in living if _may_go(u)), key=lambda u: _seen.get(u.id, 0))
            if not idle:
                raise DemosFull(FULL)
            make_room = [u.id for u in idle[:len(living) - settings.MAX_GUESTS + 1]]
            _leaving.update(make_room)
        try:
            user = await auth_service.create_user(
                db, name="Guest", email=f"guest-{uuid.uuid4().hex}@{DOMAIN}", password=None, provider=GUEST
            )
        except BaseException:  # nobody will be told to delete them
            _leaving.difference_update(make_room)
            raise
    note_visit(user)
    try:
        dataset = await _add_shop(db, user)
    except Exception:
        # Still worth opening: the Brief offers the same shop with a button.
        logger.exception("The sample shop could not be added to a demo")
        await db.rollback()
        await db.refresh(user)
        dataset = None
    return user, dataset, make_room


async def _add_shop(db: AsyncSession, user: User) -> Dataset:
    workspace = await auth_service.get_user_default_workspace(db, user.id)
    workspace.name = WORKSPACE
    body = await asyncio.to_thread(sample_data.parquet, datetime.now(UTC).date())
    key = await storage_service.upload_bytes(body, sample_data.FILE_NAME, workspace.id)
    dataset = Dataset(
        workspace_id=workspace.id, user_id=user.id, name=sample_data.NAME,
        source_type="parquet", file_path=key, eda_status="pending",
    )
    db.add(dataset)
    audit.record(db, workspace.id, user, "dataset.added", dataset.name, source="sample", thing=dataset)
    await db.commit()
    return dataset


async def load_shop(dataset_id: str) -> None:
    """Every demo gets the same shop, so a model would be paid to describe it again and again, and the
    visitor would wait for it. The wording by rules is ready at once, and nothing of their allowance is used.
    """
    with budget.without_ai():
        await eda_worker.run_eda_pipeline_impl(dataset_id)


# ── Keeping it ────────────────────────────────────────────────────────


async def keep(db: AsyncSession, user: User, *, name: str, email: str, password: str) -> None:
    """Turn the guest into an account of its own, with everything in it. Every session ends.

    The address is not confirmed by this, exactly as when someone registers. Raises EmailTaken or DemoOver.
    """
    user_id, version = user.id, user.token_version or 0
    hashed = await hash_password(password)
    try:
        # The database compares, because the demo may be being deleted at this moment.
        saved = await db.execute(
            update(User).where(
                User.id == user_id, User.provider == GUEST, func.coalesce(User.token_version, 0) == version
            ).values(
                name=name, email=email.lower(), password=hashed, provider="email",
                email_verified_at=None, token_version=version + 1,
            ).execution_options(synchronize_session=False)
        )
    except IntegrityError as exc:  # someone registered it a moment ago
        await db.rollback()
        raise EmailTaken from exc
    if not saved.rowcount:
        await db.rollback()
        raise DemoOver(ENDED)
    await db.execute(
        update(Workspace).where(Workspace.owner_id == user_id, Workspace.name == WORKSPACE)
        .values(name=f"{name[:200]}'s Workspace").execution_options(synchronize_session=False)
    )
    await db.commit()
    await db.refresh(user)
    _seen.pop(user_id, None)


# ── Deleting them ─────────────────────────────────────────────────────

_removing = asyncio.Lock()


async def remove_ended(also: Iterable[uuid.UUID] = ()) -> int:
    """Delete the demos in `also`, and the oldest of those whose time is up. Runs in the background."""
    from app.database.session import AsyncSessionLocal

    removed = 0
    async with _removing:
        before = datetime.now(UTC) - timedelta(hours=settings.GUEST_HOURS)
        async with AsyncSessionLocal() as db:
            ended = list(await db.scalars(
                select(User.id).where(User.provider == GUEST, User.created_at <= before)
                .order_by(User.created_at).limit(_REMOVED_AT_ONCE)
            ))
        for user_id in dict.fromkeys((*also, *ended)):
            try:
                removed += await _remove(user_id)
            except Exception:  # one that cannot be deleted must not keep the others
                logger.exception("Demo %s could not be deleted", user_id)
            finally:
                _leaving.discard(user_id)
                _seen.pop(user_id, None)
    if removed:
        logger.info("Deleted %s demos", removed)
    return removed


async def _remove(user_id: uuid.UUID) -> bool:
    from app.database.session import AsyncSessionLocal

    async with AsyncSessionLocal() as db:
        # Locked and read again: they may have turned it into an account since. See `keep`.
        user = await db.scalar(
            select(User).where(User.id == user_id, User.provider == GUEST).with_for_update()
        )
        if not user:
            return False
        files = await account_service.delete_account(db, user)
    await account_service.remove_files(files)
    return True


def reset() -> None:
    """Forget who was here. For tests."""
    _seen.clear()
    _leaving.clear()
