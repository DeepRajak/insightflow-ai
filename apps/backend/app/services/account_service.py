"""What people do with their own account: sign in with Google, passwords, and deleting it."""
from __future__ import annotations

import hashlib
import hmac
import html
import json
import logging
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import ColumnElement, Table, delete, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models import (
    ApiKey,
    AuditEvent,
    Base,
    Dashboard,
    Dataset,
    DeliveryChannel,
    DocumentCheck,
    Goal,
    Insight,
    Investigation,
    Query,
    Report,
    ShareLink,
    User,
    Workspace,
    WorkspaceInvite,
    WorkspaceMember,
)
from app.services import (
    audit,
    auth_service,
    dashboard_service,
    delivery_service,
    query_service,
    storage_service,
)
from app.services.google_auth import GooglePerson
from app.utils.jwt import create_reset_token, read_token
from app.utils.security import hash_password

logger = logging.getLogger(__name__)


class ResetRefused(Exception):
    """The message is safe to show."""


class AccountChanged(Exception):
    """The password or the sessions were changed by someone else meanwhile. The message is safe to show."""


class StillShared(Exception):
    """Other people are in a workspace this account owns. The message is safe to show."""


async def log(db: AsyncSession, user: User, action: str, target: str | None = None) -> None:
    """Record an account event in the person's own workspace. The caller commits."""
    workspace = await auth_service.get_user_default_workspace(db, user.id)
    if workspace:
        audit.record(db, workspace.id, user, action, target)


# ── Google ────────────────────────────────────────────────────────────


async def _give_back(db: AsyncSession, user: User) -> list[str]:
    """This person has just proven that the address is theirs. Returns what that ended, in words.

    If it was never proven before, a stranger may have made the account. Whatever could let them
    back in ends with their password: other people in it, open invites, API keys, deliveries and
    public links. The data stays, and the log names who was removed. The caller commits.
    """
    if not await auth_service.confirm_address(db, user):
        return []
    ended, now = ["the old password"], datetime.now(UTC)
    # Locked, so nobody joins and nothing is added while this looks. See `dependencies.look_again`.
    owned = list(await db.scalars(select(Workspace.id).where(Workspace.owner_id == user.id).with_for_update()))

    async def end(what: str, statement: Any) -> None:
        if (await db.execute(statement.execution_options(synchronize_session=False))).rowcount:
            ended.append(what)

    others = (await db.execute(
        select(WorkspaceMember.workspace_id, WorkspaceMember.role, User.email)
        .join(User, User.id == WorkspaceMember.user_id)
        .where(WorkspaceMember.workspace_id.in_(owned), WorkspaceMember.user_id != user.id)
    )).all()
    for workspace_id, role, email in others:
        audit.record(db, workspace_id, user, "team.removed", email, role=role)
    await end("access for other people", delete(WorkspaceMember).where(
        WorkspaceMember.workspace_id.in_(owned), WorkspaceMember.user_id != user.id))
    await end("open invites", delete(WorkspaceInvite).where(
        WorkspaceInvite.workspace_id.in_(owned), WorkspaceInvite.accepted_at.is_(None)))
    await end("API keys", update(ApiKey).where(
        ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None)).values(revoked_at=now))
    await end("deliveries", update(DeliveryChannel).where(
        DeliveryChannel.workspace_id.in_(owned), DeliveryChannel.active.is_(True)
    ).values(active=False, last_error=(
        "Switched off because the owner of this account confirmed their address. "
        "Turn it on again only if you know where it goes."
    )))
    links = await db.execute(
        update(ShareLink).where(ShareLink.revoked_at.is_(None), ShareLink.investigation_id.in_(
            select(Investigation.id).where(Investigation.workspace_id.in_(owned))
        )).values(revoked_at=now).execution_options(synchronize_session=False)
    )
    boards = (await db.scalars(
        select(Dashboard).where(Dashboard.workspace_id.in_(owned), Dashboard.is_public.is_(True))
    )).all()
    for board in boards:
        dashboard_service.close_link(board)
    if links.rowcount or boards:
        ended.append("public links")
    await log(db, user, "auth.password_removed")
    return ended


async def sign_in_with_google(db: AsyncSession, person: GooglePerson) -> tuple[User, list[str]]:
    """Find the account with this address, or open one. Also returns what `_give_back` ended."""
    user = await auth_service.get_user_by_email(db, person.email)
    if user is None:
        try:
            user = await auth_service.create_user(
                db, name=person.name, email=person.email, password=None, provider="google"
            )
        except auth_service.EmailTaken:  # a second click got there first
            user = await auth_service.get_user_by_email(db, person.email)
    ended = await _give_back(db, user)
    if not user.password:
        user.provider = "google"
    await log(db, user, "auth.sign_in", "Google")
    await db.commit()
    return user, ended


# ── Passwords ─────────────────────────────────────────────────────────


# For the answer to a new password, when it ended any.
KEYS_ENDED = "Your API keys ended with the old password. Make new ones in Settings, under Claude and MCP."


async def _end_keys(db: AsyncSession, user: User) -> int:
    """Whoever knew the old password may have made one, and it opens the same data. Returns how many.

    Call it after the row of the person has changed: that lock is the one `api_keys.create_key` waits for.
    """
    ended = await db.execute(
        update(ApiKey).where(ApiKey.user_id == user.id, ApiKey.revoked_at.is_(None))
        .values(revoked_at=datetime.now(UTC)).execution_options(synchronize_session=False)
    )
    return ended.rowcount


def _about_keys(ended: int) -> str | None:
    return f"{ended} API {'key' if ended == 1 else 'keys'} ended too" if ended else None


async def set_password(db: AsyncSession, user: User, password: str) -> int:
    """Every session and API key ends. The caller hands out new tokens to the one that asked.

    Returns how many keys that were.
    """
    if not await auth_service.change_password(db, user, password):
        await db.rollback()
        raise AccountChanged("Your account was changed while this was being saved. Sign in again.")
    keys = await _end_keys(db, user)
    await log(db, user, "auth.password_changed", _about_keys(keys))
    await db.commit()
    return keys


def _state(user: User) -> str:
    """Changes with the password and with token_version, so a reset link works once."""
    message = f"reset:{user.id}:{user.password or ''}:{user.token_version or 0}"
    return hmac.new(settings.JWT_SECRET_KEY.encode(), message.encode(), hashlib.sha256).hexdigest()[:32]


def reset_email_for(user: User) -> dict[str, Any]:
    """What `send_reset` needs, read before the database session closes."""
    return {"user_id": user.id, "name": user.name, "email": user.email, "state": _state(user)}


async def send_reset(user_id: uuid.UUID, name: str, email: str, state: str) -> None:
    """Runs after the answer was sent, so how long it takes tells nobody that the account exists."""
    link = f"{settings.FRONTEND_URL.rstrip('/')}/reset-password?token={create_reset_token(user_id, state)}"
    note = "The link works once, for an hour. If you did not ask for this, ignore it: nothing has changed."
    page = (
        '<div style="background:#FAF7F2;padding:32px 16px;font-family:Helvetica,Arial,sans-serif;color:#0A0A0A;'
        'font-size:16px;line-height:1.5"><div style="max-width:560px;margin:0 auto">'
        '<h1 style="font-size:26px;margin:0 0 16px">Choose a new password</h1>'
        f"<p>Hello {html.escape(name)}, someone asked to reset the password of your InsightFlow account.</p>"
        f'<p><a href="{html.escape(link)}" style="background:#0A0A0A;color:#FFFEFB;padding:12px 20px;'
        f'text-decoration:none;display:inline-block">Choose a new password</a></p><p>{note}</p></div></div>'
    )
    try:
        await delivery_service._post(
            "https://api.resend.com/emails", who="The email service",
            headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
            content=json.dumps({
                "from": settings.EMAIL_FROM, "to": [email], "subject": "Choose a new InsightFlow password",
                "html": page, "text": f"Hello {name},\n\nChoose a new password here:\n{link}\n\n{note}",
            }).encode(),
        )
    except delivery_service.DeliveryFailed as exc:
        logger.error("Reset email for user %s was not sent: %s", user_id, exc)


async def reset_password(db: AsyncSession, token: str, password: str) -> tuple[User, list[str]]:
    """Also returns what this ended: the list from `_give_back`, or only "API keys" for an address that was confirmed."""
    payload = read_token(token, "reset")
    user = await db.get(User, payload["sub"]) if payload else None

    def still_good() -> bool:
        return user is not None and hmac.compare_digest(str(payload.get("state")), _state(user))

    refused = ResetRefused("This link has expired or was already used. Ask for a new one.")
    if not still_good():
        raise refused
    hashed = await hash_password(password)
    # Read again under a lock: hashing takes a while, and the same link may have been sent twice.
    await db.refresh(user, with_for_update=True)
    if not still_good():
        raise refused
    ended = await _give_back(db, user)
    user.password = hashed
    auth_service.end_sessions(user)
    keys = await _end_keys(db, user)
    if keys:
        ended.append("API keys")
    await log(db, user, "auth.password_reset", _about_keys(keys))
    await db.commit()
    return user, ended


# ── Deleting an account ───────────────────────────────────────────────

# Work this person left in someone else's workspace needs an author: that workspace's owner.
HANDED_OVER = (
    Dataset.user_id, Dashboard.user_id, Report.user_id, Investigation.user_id,
    DocumentCheck.user_id, Goal.user_id, Query.user_id,
)
# These only note who did something and can be empty.
FORGOTTEN = (
    Insight.acknowledged_by, Investigation.outcome_by, Query.verified_by, DeliveryChannel.created_by,
    ShareLink.created_by, WorkspaceInvite.invited_by, AuditEvent.user_id,
)
REMOVED = (ApiKey.user_id, WorkspaceMember.user_id)


def _inside(table: Table, workspaces: list[uuid.UUID]) -> ColumnElement[bool] | None:
    """The rows of a table that are part of these workspaces, however they are tied to them."""
    if "workspace_id" in table.c:
        return table.c.workspace_id.in_(workspaces)
    if "dataset_id" in table.c:
        return table.c.dataset_id.in_(select(Dataset.id).where(Dataset.workspace_id.in_(workspaces)))
    if "investigation_id" in table.c:
        return table.c.investigation_id.in_(
            select(Investigation.id).where(Investigation.workspace_id.in_(workspaces))
        )
    return None


async def delete_account(db: AsyncSession, user: User) -> list[str]:
    """Delete the person and the workspaces they own. Returns the storage keys to remove next.

    Every step is spelled out, children first, and does not lean on ON DELETE rules.
    """
    owned = {
        w.id: w.name for w in (await db.execute(
            # Locked, so nobody can join between this check and the delete.
            select(Workspace).where(Workspace.owner_id == user.id).with_for_update()
        )).scalars()
    }
    ids = list(owned)
    shared = await db.scalar(
        select(WorkspaceMember.workspace_id)
        .where(WorkspaceMember.workspace_id.in_(ids), WorkspaceMember.user_id != user.id).limit(1)
    )
    if shared:
        raise StillShared(
            f"Other people are in {owned[shared]}. Remove them under Settings, Team, then delete your account."
        )

    datasets = (await db.execute(
        select(Dataset.id, Dataset.file_path, Dataset.clean_path).where(Dataset.workspace_id.in_(ids))
    )).all()
    pdfs = (await db.execute(select(Report.pdf_path).where(Report.workspace_id.in_(ids)))).scalars()
    files = [key for key in (*(k for d in datasets for k in d[1:]), *pdfs) if key]

    joined = (await db.execute(
        select(WorkspaceMember.workspace_id, WorkspaceMember.role)
        .where(WorkspaceMember.user_id == user.id, WorkspaceMember.workspace_id.not_in(ids))
    )).all()
    for workspace_id, role in joined:
        audit.record(db, workspace_id, user, "team.left", user.email, role=role)
    await db.flush()

    async def run(statement: Any) -> None:
        await db.execute(statement.execution_options(synchronize_session=False))

    for table in reversed(Base.metadata.sorted_tables):
        rows = _inside(table, ids)
        if rows is not None:
            await run(delete(table).where(rows))
    await run(delete(Workspace).where(Workspace.id.in_(ids)))

    for column in HANDED_OVER:
        table = column.class_.__table__
        owner = select(Workspace.owner_id)
        if "workspace_id" in table.c:
            owner = owner.where(Workspace.id == table.c.workspace_id)
        else:
            owner = owner.join(Dataset, Dataset.workspace_id == Workspace.id).where(Dataset.id == table.c.dataset_id)
        values = {column.name: owner.correlate(table).scalar_subquery()}
        if "updated_at" in table.c:
            values["updated_at"] = table.c.updated_at  # a new author is not a change to the work
        await run(update(table).where(table.c[column.name] == user.id).values(values))
    for column in FORGOTTEN:
        table = column.class_.__table__
        await run(update(table).where(table.c[column.name] == user.id).values({column.name: None}))
    for column in (*REMOVED, User.id):
        await run(delete(column.class_).where(column == user.id))
    await db.commit()

    for dataset_id, *_ in datasets:
        query_service.evict_dataset(str(dataset_id))
    return files


async def remove_files(keys: list[str]) -> None:
    """After the commit: a file without a row can be cleaned up later, a row without its file is broken."""
    for key in keys:
        try:
            await storage_service.delete_object(key)
        except Exception as exc:
            logger.warning("Left behind in storage after an account was deleted: %s (%s)", key, exc)
