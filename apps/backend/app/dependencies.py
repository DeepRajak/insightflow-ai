"""FastAPI dependencies: who is asking, in which workspace, and what they may do there.

Permission is decided here and not in each route. `get_current_workspace` lets a viewer
read, and needs at least an editor for anything that is not a GET, so a new route is
closed to viewers unless it says otherwise. What a demo may not do is listed in one place,
`guest_service.REFUSED`. A new route that reaches other people or systems belongs there too.
"""
from __future__ import annotations

import uuid
from dataclasses import dataclass

from fastapi import Depends, Header, HTTPException, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.models.user import User, Workspace, WorkspaceMember
from app.services import guest_service, team_service
from app.services.auth_service import get_user_by_id, get_user_default_workspace, is_guest
from app.utils.jwt import SESSION_ENDED, bearer_token, decode_token

_NEEDS = {
    "editor": "You can view this workspace but not change it. Ask an admin for the editor role.",
    "admin": "Only an admin or the owner can do that.",
}


@dataclass
class Access:
    user: User
    workspace: Workspace
    role: str

    def need(self, role: str) -> None:
        if not team_service.at_least(self.role, role):
            raise HTTPException(status.HTTP_403_FORBIDDEN, _NEEDS[role])


async def get_current_user(
    request: Request,
    authorization: str | None = Header(default=None),
    db: AsyncSession = Depends(get_db),
) -> User:
    token = bearer_token(authorization)
    if not token:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Sign in first.")
    payload = decode_token(token)
    user = await get_user_by_id(db, payload["sub"])
    if not user or payload.get("ver", 0) != (user.token_version or 0):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_ENDED)
    if is_guest(user):
        if guest_service.is_over(user):
            raise HTTPException(status.HTTP_401_UNAUTHORIZED, guest_service.ENDED)
        if refused := guest_service.refusal(request):
            raise HTTPException(status.HTTP_403_FORBIDDEN, refused)
        guest_service.note_visit(user)
    return user


async def access_to(db: AsyncSession, user: User, workspace_id: uuid.UUID | None) -> Access:
    """Open the workspace asked for, or the person's own when none is named."""
    if workspace_id is None:
        own = await get_user_default_workspace(db, user.id)
        if not own:
            raise HTTPException(status.HTTP_500_INTERNAL_SERVER_ERROR, "No workspace for user")
        return Access(user, own, "owner")
    workspace = await db.get(Workspace, workspace_id)
    role = await team_service.role_in(db, workspace, user.id) if workspace else None
    if not workspace or not role:
        # The same answer for "not yours" and "does not exist".
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not in that workspace.")
    return Access(user, workspace, role)


async def get_access(
    x_workspace_id: str | None = Header(default=None),
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> Access:
    """Membership only. The route checks the role itself with `access.need(...)`."""
    try:
        wanted = uuid.UUID(x_workspace_id) if x_workspace_id else None
    except ValueError as exc:
        raise HTTPException(status.HTTP_403_FORBIDDEN, "You are not in that workspace.") from exc
    return await access_to(db, user, wanted)


async def look_again(db: AsyncSession, access: Access) -> None:
    """Call this before saving something that outlives the session: an API key, an invite, a delivery.

    The owner may have taken the account back, or removed this person, since the request began.
    The lock is held until the commit, and `account_service._give_back` takes the same one, so
    either this sees that or that ends what is saved here.
    """
    await db.execute(select(Workspace.id).where(Workspace.id == access.workspace.id).with_for_update())
    version = await db.scalar(select(func.coalesce(User.token_version, 0)).where(User.id == access.user.id))
    inside = access.workspace.owner_id == access.user.id or await db.scalar(
        select(WorkspaceMember.role).where(
            WorkspaceMember.workspace_id == access.workspace.id, WorkspaceMember.user_id == access.user.id
        )
    )
    if version != (access.user.token_version or 0) or not inside:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_ENDED)


async def get_current_workspace(request: Request, access: Access = Depends(get_access)) -> Workspace:
    if request.method not in ("GET", "HEAD"):
        access.need("editor")
    return access.workspace


async def get_workspace_to_ask(access: Access = Depends(get_access)) -> Workspace:
    """For questions and investigations, which use POST but change nothing a team relies on."""
    return access.workspace


async def require_admin(access: Access = Depends(get_access)) -> Access:
    access.need("admin")
    return access
