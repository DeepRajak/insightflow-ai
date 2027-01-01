"""User + workspace creation and auth lookups."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime

from sqlalchemy import func, select, update
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, Workspace, WorkspaceMember
from app.utils.security import hash_password, verify_password

GUEST = "guest"  # User.provider of a demo, see guest_service


class EmailTaken(Exception):
    """There is an account with this address already."""


def is_guest(user: User) -> bool:
    return user.provider == GUEST


async def get_user_by_email(db: AsyncSession, email: str) -> User | None:
    res = await db.execute(select(User).where(User.email == email.lower()))
    return res.scalar_one_or_none()


async def get_user_by_id(db: AsyncSession, user_id: uuid.UUID) -> User | None:
    return await db.get(User, user_id)


async def create_user(
    db: AsyncSession,
    *,
    name: str,
    email: str,
    password: str | None,
    provider: str = "email",
) -> User:
    """Create user + a default workspace + an owner membership row.

    No password means Google vouched for the address, except for a guest, who has none to vouch for.
    """
    vouched = not password and provider != GUEST
    user = User(
        name=name,
        email=email.lower(),
        password=await hash_password(password) if password else None,
        provider=provider,
        email_verified_at=datetime.now(UTC) if vouched else None,
    )
    db.add(user)
    try:
        await db.flush()
    except IntegrityError as exc:  # someone else registered it a moment ago
        await db.rollback()
        raise EmailTaken from exc

    workspace = Workspace(owner_id=user.id, name=f"{name[:200]}'s Workspace")
    db.add(workspace)
    await db.flush()

    membership = WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner")
    db.add(membership)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    user = await get_user_by_email(db, email)
    # Checked even without an account, so the time taken does not tell which addresses have one.
    right = await verify_password(password, user.password if user else None)
    return user if right else None


def address_confirmed(user: User) -> bool:
    """An account without a password was opened through Google, unless it is a demo."""
    return not is_guest(user) and (user.email_verified_at is not None or user.password is None)


def end_sessions(user: User) -> None:
    """Every token given out so far stops working."""
    user.token_version = (user.token_version or 0) + 1


async def confirm_address(db: AsyncSession, user: User) -> bool:
    """Google or an emailed link has shown that this person owns the address.

    Registering does not check that, so someone else may have made the account first and be
    waiting with its password. When the address was never confirmed, the password and the
    sessions end here. Returns whether that was needed. The caller commits.

    The database compares and counts, not the copy in `user`: that can be older than a
    password change which is being saved at this moment.
    """
    if user.email_verified_at or is_guest(user):  # nobody can own a demo's made-up address
        return False
    now = datetime.now(UTC)
    mine = update(User).where(User.id == user.id, User.email_verified_at.is_(None)).execution_options(
        synchronize_session=False
    )
    ended = await db.execute(mine.where(User.password.is_not(None)).values(
        password=None, email_verified_at=now, token_version=func.coalesce(User.token_version, 0) + 1
    ))
    await db.execute(mine.values(email_verified_at=now))
    await db.refresh(user)
    return ended.rowcount > 0


async def change_password(db: AsyncSession, user: User, password: str) -> bool:
    """Save a new password and end every session, if the account is still as this request found it."""
    if is_guest(user):  # it becomes an account through `guest_service.keep`, which also asks for an address
        return False
    version = user.token_version or 0
    values = {"password": await hash_password(password), "token_version": version + 1}
    if not user.password:  # only Google could have let them in so far, so their address is confirmed
        values["email_verified_at"] = user.email_verified_at or datetime.now(UTC)
    saved = await db.execute(
        update(User).where(
            User.id == user.id, func.coalesce(User.token_version, 0) == version,
            User.password.is_not_distinct_from(user.password),
        ).values(values).execution_options(synchronize_session=False)
    )
    if not saved.rowcount:
        return False
    await db.refresh(user)
    return True


async def get_user_default_workspace(db: AsyncSession, user_id: uuid.UUID) -> Workspace | None:
    res = await db.execute(
        select(Workspace).where(Workspace.owner_id == user_id).order_by(Workspace.created_at).limit(1)
    )
    return res.scalar_one_or_none()
