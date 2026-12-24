"""Workspaces, the people in them, and the activity log."""

import uuid
from datetime import UTC, datetime
from typing import Annotated, Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel, StringConstraints
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import in_utc
from app.config import settings
from app.database.session import get_db
from app.dependencies import Access, get_access, get_current_user, look_again, require_admin
from app.middleware.rate_limit import limiter
from app.models.team import WorkspaceInvite
from app.models.user import User, Workspace, WorkspaceMember
from app.schemas.auth import Email
from app.services import audit, team_service

router = APIRouter(tags=["team"])

Role = Literal["viewer", "editor", "admin"]
_MOST_EVENTS = 10_000  # in one export. All of them are in memory at once.


class Rename(BaseModel):
    name: Annotated[str, StringConstraints(strip_whitespace=True, min_length=1, max_length=120)]


class InviteRequest(BaseModel):
    email: Email
    role: Role = "viewer"


class RoleChange(BaseModel):
    role: Role


@router.get("/workspaces")
async def my_workspaces(
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> list[dict[str, Any]]:
    return [
        {"id": str(w.id), "name": w.name, "role": role}
        for w, role in await team_service.workspaces_of(db, user)
    ]


@router.put("/workspaces/current")
async def rename_workspace(
    payload: Rename, access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    audit.record(db, access.workspace.id, access.user, "workspace.renamed", payload.name, was=access.workspace.name)
    access.workspace.name = payload.name
    await db.commit()
    return {"id": str(access.workspace.id), "name": access.workspace.name}


def _invite(row: WorkspaceInvite) -> dict[str, Any]:
    return {"id": str(row.id), "email": row.email, "role": row.role, "expires_at": row.expires_at.isoformat()}


@router.get("/team")
async def get_team(access: Access = Depends(get_access), db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    rows = await db.execute(
        select(User, WorkspaceMember.role).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == access.workspace.id).order_by(User.name)
    )
    members = []
    for person, stored in rows.all():
        role = "owner" if person.id == access.workspace.owner_id else team_service.known_role(stored)
        members.append({
            "id": str(person.id), "name": person.name, "email": person.email, "role": role,
            "you": person.id == access.user.id, "manageable": team_service.may_manage(access.role, role),
        })
    members.sort(key=lambda m: (-team_service.RANK[m["role"]], m["name"].lower()))
    admin = team_service.at_least(access.role, "admin")
    return {
        "workspace": {"id": str(access.workspace.id), "name": access.workspace.name},
        "role": access.role, "members": members,
        "invites": [_invite(i) for i in await team_service.pending_invites(db, access.workspace.id)] if admin else [],
    }


@router.post("/team/invites", status_code=201)
@limiter.limit("20/minute")
async def create_invite(
    request: Request, payload: InviteRequest,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    await look_again(db, access)
    row, token = await team_service.invite(
        db, access.workspace, access.user, access.role, payload.email, payload.role
    )
    audit.record(db, access.workspace.id, access.user, "team.invited", row.email, role=row.role)
    await db.commit()
    return {**_invite(row), "url": f"{settings.FRONTEND_URL.rstrip('/')}/invite/{token}"}


@router.delete("/team/invites/{invite_id}")
async def cancel_invite(
    invite_id: uuid.UUID, access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    row = await db.get(WorkspaceInvite, invite_id)
    if not row or row.workspace_id != access.workspace.id or row.accepted_at:
        raise HTTPException(404, "Invite not found")
    audit.record(db, access.workspace.id, access.user, "team.invite_cancelled", row.email)
    await db.delete(row)
    await db.commit()
    return {"status": "cancelled"}


@router.put("/team/members/{user_id}")
async def change_role(
    user_id: uuid.UUID, payload: RoleChange,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row, person = await team_service.member(db, access.workspace, user_id)
    current = await team_service.role_in(db, access.workspace, user_id) or "viewer"
    if not team_service.may_manage(access.role, current) or not team_service.may_manage(access.role, payload.role):
        raise HTTPException(403, "The owner's role cannot change." if current == "owner" else "Only the owner can manage admins.")
    audit.record(db, access.workspace.id, access.user, "team.role_changed", person.email, was=current, now=payload.role)
    row.role = payload.role
    await db.commit()
    return {"id": str(user_id), "role": row.role}


@router.delete("/team/members/{user_id}")
async def remove_member(
    user_id: uuid.UUID, access: Access = Depends(get_access), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    """An admin removes someone, or anyone but the owner leaves."""
    row, person = await team_service.member(db, access.workspace, user_id)
    role = await team_service.role_in(db, access.workspace, user_id) or "viewer"
    leaving = user_id == access.user.id
    if role == "owner":
        raise HTTPException(409, "The owner cannot leave or be removed.")
    if not leaving and not team_service.may_manage(access.role, role):
        raise HTTPException(403, "You cannot remove this person.")
    audit.record(db, access.workspace.id, access.user, "team.left" if leaving else "team.removed", person.email, role=role)
    await db.delete(row)
    await db.commit()
    return {"status": "removed"}


# ── The other side of an invite ───────────────────────────────────────


@router.get("/invites/{token}")
@limiter.limit("30/minute")
async def read_invite(request: Request, token: str, db: AsyncSession = Depends(get_db)) -> dict[str, Any]:
    """Works signed out, so the page can say what the invite is for. The token is the secret."""
    row = await team_service.find_invite(db, token)
    workspace = await db.get(Workspace, row.workspace_id)
    inviter = await db.get(User, row.invited_by) if row.invited_by else None
    return {
        "workspace": workspace.name if workspace else "", "role": row.role, "email": row.email,
        "invited_by": inviter.name if inviter else None,
    }


@router.post("/invites/{token}/accept")
@limiter.limit("30/minute")
async def accept_invite(
    request: Request, token: str, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    workspace, role, joined = await team_service.accept(db, token, user)
    if joined:
        audit.record(db, workspace.id, user, "team.joined", user.email, role=role)
    await db.commit()
    return {"id": str(workspace.id), "name": workspace.name, "role": role}


# ── Activity ──────────────────────────────────────────────────────────


@router.get("/audit")
async def activity(
    limit: int = 50, before: datetime | None = None, area: str | None = None, actor: str | None = None,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    limit = max(1, min(limit, 200))
    events, more = await audit.page(
        db, access.workspace.id, limit=limit, before=in_utc(before), area=area, actor=actor
    )
    return {
        "more": more,
        "events": [
            {
                "id": str(e.id), "actor": e.actor, "action": e.action, "label": audit.ACTIONS.get(e.action, e.action),
                "target": e.target, "target_id": str(e.target_id) if e.target_id else None,
                "detail": e.detail or {}, "via": e.via,
                "at": (e.created_at if e.created_at.tzinfo else e.created_at.replace(tzinfo=UTC)).isoformat(),
            }
            for e in events
        ],
    }


@router.get("/audit/export")
async def export_activity(
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> Response:
    events = await audit.list_events(db, access.workspace.id, limit=_MOST_EVENTS)
    text = audit.to_csv(events)
    name = "insightflow-activity" + (f"-newest-{_MOST_EVENTS}" if len(events) == _MOST_EVENTS else "")
    audit.record(db, access.workspace.id, access.user, "audit.exported", rows=len(events))
    await db.commit()
    return Response(
        text, media_type="text/csv; charset=utf-8",
        headers={"Content-Disposition": f'attachment; filename="{name}.csv"'},
    )
