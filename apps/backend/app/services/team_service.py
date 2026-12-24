"""Who can do what in a workspace.

viewer  reads everything and asks questions
editor  also changes data, definitions, goals and dashboards, and shares findings
admin   also manages editors and viewers, deliveries and the activity log
owner   the one person the workspace belongs to; also manages admins
"""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime, timedelta

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.team import WorkspaceInvite
from app.models.user import User, Workspace, WorkspaceMember

RANK = {"viewer": 0, "editor": 1, "admin": 2, "owner": 3}
INVITE_DAYS = 7
MAX_PENDING = 50
_GONE = "This invite has expired, was cancelled or has been used. Ask for a new one."


def at_least(role: str, needed: str) -> bool:
    return RANK.get(role, -1) >= RANK[needed]


async def role_in(db: AsyncSession, workspace: Workspace, user_id: uuid.UUID) -> str | None:
    if workspace.owner_id == user_id:
        return "owner"
    member = await db.get(WorkspaceMember, (workspace.id, user_id))
    return known_role(member.role) if member else None


def known_role(stored: str) -> str:
    """Anything unexpected in the database gives the least access."""
    return stored if stored in ("viewer", "editor", "admin") else "viewer"


async def workspaces_of(db: AsyncSession, user: User) -> list[tuple[Workspace, str]]:
    """Their own first, then the ones they were invited to."""
    owned = await db.execute(
        select(Workspace).where(Workspace.owner_id == user.id).order_by(Workspace.created_at)
    )
    out = [(w, "owner") for w in owned.scalars()]
    joined = await db.execute(
        select(Workspace, WorkspaceMember.role)
        .join(WorkspaceMember, WorkspaceMember.workspace_id == Workspace.id)
        .where(WorkspaceMember.user_id == user.id, Workspace.owner_id != user.id)
        .order_by(Workspace.name)
    )
    return out + [tuple(row) for row in joined.all()]


def may_manage(actor_role: str, target_role: str) -> bool:
    """The owner manages everyone else. Admins manage editors and viewers."""
    return at_least(actor_role, "admin") and RANK[target_role] < RANK[actor_role]


def _hash(token: str) -> str:
    return hashlib.sha256(token.encode()).hexdigest()


async def invite(
    db: AsyncSession, workspace: Workspace, actor: User, actor_role: str, email: str, role: str
) -> tuple[WorkspaceInvite, str]:
    """Returns the invite and its secret, which is not stored."""
    if not may_manage(actor_role, role):
        raise HTTPException(403, "Only the owner can invite an admin." if role == "admin" else "You cannot invite people.")
    email = email.strip().lower()
    existing = await db.scalar(select(User).where(User.email == email))
    if existing and await role_in(db, workspace, existing.id):
        raise HTTPException(409, f"{email} is already in this workspace.")
    pending = await pending_invites(db, workspace.id)
    for old in pending:
        if old.email == email:
            await db.delete(old)  # the newest link is the only one that works
    pending = [p for p in pending if p.email != email]
    if len(pending) >= MAX_PENDING:
        raise HTTPException(409, f"There are {len(pending)} open invites, which is the most a workspace can have. Cancel some first.")
    token = secrets.token_urlsafe(32)
    row = WorkspaceInvite(
        workspace_id=workspace.id, invited_by=actor.id, email=email, role=role,
        token_hash=_hash(token), expires_at=datetime.now(UTC) + timedelta(days=INVITE_DAYS),
    )
    db.add(row)
    return row, token


async def pending_invites(db: AsyncSession, workspace_id: uuid.UUID) -> list[WorkspaceInvite]:
    rows = await db.execute(
        select(WorkspaceInvite).where(
            WorkspaceInvite.workspace_id == workspace_id,
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.expires_at > datetime.now(UTC),
        ).order_by(WorkspaceInvite.created_at.desc())
    )
    return list(rows.scalars())


async def find_invite(db: AsyncSession, token: str) -> WorkspaceInvite:
    row = await db.scalar(
        select(WorkspaceInvite).where(
            WorkspaceInvite.token_hash == _hash(token),
            WorkspaceInvite.accepted_at.is_(None),
            WorkspaceInvite.expires_at > datetime.now(UTC),
        )
    )
    if not row:
        raise HTTPException(404, _GONE)
    return row


async def accept(db: AsyncSession, token: str, user: User) -> tuple[Workspace, str, bool]:
    """Joining takes both the link and an account with the invited address. The flag says they are new here.

    Neither is enough alone. Anyone can register an address they do not own, so an invite is
    never shown or applied to an account because its address matches.
    """
    row = await find_invite(db, token)
    if row.email != user.email.lower():
        raise HTTPException(403, "This invite is for a different email address. Sign in with that one.")
    # Locked first, as deleting it does. Then the invite is read again: a second click, or someone
    # cancelling it, may have been faster.
    workspace = await db.get(Workspace, row.workspace_id, with_for_update=True, populate_existing=True)
    if not workspace:
        raise HTTPException(404, "That workspace no longer exists.")
    row = await db.scalar(
        select(WorkspaceInvite).where(WorkspaceInvite.id == row.id).execution_options(populate_existing=True)
    )
    role = await role_in(db, workspace, user.id)
    if row and row.accepted_at and role:
        return workspace, role, False
    if not row or row.accepted_at:
        raise HTTPException(404, _GONE)
    joined = role is None
    if joined:
        db.add(WorkspaceMember(workspace_id=workspace.id, user_id=user.id, role=row.role))
    row.accepted_at = datetime.now(UTC)
    return workspace, role or row.role, joined


async def member(db: AsyncSession, workspace: Workspace, user_id: uuid.UUID) -> tuple[WorkspaceMember, User]:
    row = await db.get(WorkspaceMember, (workspace.id, user_id))
    person = await db.get(User, user_id)
    if not row or not person:
        raise HTTPException(404, "That person is not in this workspace.")
    return row, person
