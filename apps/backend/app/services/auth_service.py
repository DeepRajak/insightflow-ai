"""User + workspace creation and auth lookups."""
from __future__ import annotations

import uuid

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.user import User, Workspace, WorkspaceMember
from app.utils.security import hash_password, verify_password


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
    """Create user + a default workspace + an owner membership row."""
    user = User(
        name=name,
        email=email.lower(),
        password=hash_password(password) if password else None,
        provider=provider,
    )
    db.add(user)
    await db.flush()

    workspace = Workspace(owner_id=user.id, name=f"{name}'s Workspace")
    db.add(workspace)
    await db.flush()

    membership = WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role="owner")
    db.add(membership)
    await db.commit()
    await db.refresh(user)
    return user


async def authenticate_user(db: AsyncSession, email: str, password: str) -> User | None:
    user = await get_user_by_email(db, email)
    if not user or not user.password:
        return None
    if not verify_password(password, user.password):
        return None
    return user


async def get_user_default_workspace(db: AsyncSession, user_id: uuid.UUID) -> Workspace | None:
    res = await db.execute(
        select(Workspace).where(Workspace.owner_id == user_id).limit(1)
    )
    return res.scalar_one_or_none()
