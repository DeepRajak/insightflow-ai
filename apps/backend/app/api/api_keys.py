"""API key management endpoints (used by MCP clients)."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import Access, get_access, get_current_user, look_again
from app.models.insight import ApiKey
from app.models.user import User, Workspace
from app.schemas.insight import ApiKeyCreatedResponse, ApiKeyCreateRequest, ApiKeyResponse
from app.services import audit
from app.services.auth_service import get_user_default_workspace

router = APIRouter(prefix="/api-keys", tags=["api-keys"])

PREFIX = "ifk_"
MOST_KEYS = 10  # working at the same time, for one person


def _generate_key() -> tuple[str, str, str]:
    """Returns (plaintext, sha256_hash, display_prefix)."""
    secret = secrets.token_urlsafe(22)
    plaintext = f"{PREFIX}{secret}"
    digest = hashlib.sha256(plaintext.encode()).hexdigest()
    display = plaintext[: 12]
    return plaintext, digest, display


@router.get("", response_model=list[ApiKeyResponse])
async def list_keys(
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    res = await db.execute(
        select(ApiKey, Workspace.name).outerjoin(Workspace, Workspace.id == ApiKey.workspace_id)
        .where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())
    )
    return [ApiKeyResponse.model_validate(k).model_copy(update={"workspace": name}) for k, name in res.all()]


@router.post("", response_model=ApiKeyCreatedResponse, status_code=201)
async def create_key(
    payload: ApiKeyCreateRequest,
    access: Access = Depends(get_access),
    db: AsyncSession = Depends(get_db),
):
    # A password change takes the same lock, so either this sees it below, or it ends the key made here.
    await db.execute(select(User.id).where(User.id == access.user.id).with_for_update())
    await look_again(db, access)
    working = await db.scalar(
        select(func.count(ApiKey.id)).where(ApiKey.user_id == access.user.id, ApiKey.revoked_at.is_(None))
    )
    if working and working >= MOST_KEYS:
        raise HTTPException(409, f"You have {working} keys, and {MOST_KEYS} is the most. Revoke one you no longer use first.")
    plaintext, digest, prefix = _generate_key()
    key = ApiKey(
        user_id=access.user.id,
        workspace_id=access.workspace.id,
        name=payload.name,
        key_hash=digest,
        prefix=prefix,
    )
    db.add(key)
    audit.record(db, access.workspace.id, access.user, "key.created", key.name, prefix=prefix)
    await db.commit()
    await db.refresh(key)
    return ApiKeyCreatedResponse(
        id=key.id,
        name=key.name,
        prefix=key.prefix,
        plaintext=plaintext,
        created_at=key.created_at,
    )


@router.delete("/{key_id}")
async def revoke_key(
    key_id: uuid.UUID,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
) -> dict:
    key = await db.get(ApiKey, key_id)
    if not key or key.user_id != user.id:
        raise HTTPException(404, "Key not found")
    key.revoked_at = datetime.now(UTC)
    own = None if key.workspace_id else await get_user_default_workspace(db, user.id)
    where = key.workspace_id or (own.id if own else None)
    if where:
        audit.record(db, where, user, "key.revoked", key.name, prefix=key.prefix)
    await db.commit()
    return {"status": "revoked"}


async def resolve_api_key(plaintext: str, db: AsyncSession) -> tuple[User, uuid.UUID | None] | None:
    """Whose key it is and which workspace it opens. Membership is checked again by the caller."""
    digest = hashlib.sha256(plaintext.encode()).hexdigest()
    res = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == digest, ApiKey.revoked_at.is_(None))
    )
    key = res.scalar_one_or_none()
    if not key:
        return None
    key.last_used_at = datetime.now(UTC)
    await db.commit()
    user = await db.get(User, key.user_id)
    return (user, key.workspace_id) if user else None
