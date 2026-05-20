"""API key management endpoints (used by MCP clients)."""
from __future__ import annotations

import hashlib
import secrets
import uuid
from datetime import UTC, datetime

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user
from app.models.insight import ApiKey
from app.models.user import User
from app.schemas.insight import ApiKeyCreatedResponse, ApiKeyCreateRequest, ApiKeyResponse

router = APIRouter(prefix="/api-keys", tags=["api-keys"])

PREFIX = "ifk_"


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
        select(ApiKey).where(ApiKey.user_id == user.id).order_by(ApiKey.created_at.desc())
    )
    return [ApiKeyResponse.model_validate(k) for k in res.scalars()]


@router.post("", response_model=ApiKeyCreatedResponse, status_code=201)
async def create_key(
    payload: ApiKeyCreateRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    plaintext, digest, prefix = _generate_key()
    key = ApiKey(
        user_id=user.id,
        name=payload.name,
        key_hash=digest,
        prefix=prefix,
    )
    db.add(key)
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
    await db.commit()
    return {"status": "revoked"}


async def resolve_api_key(plaintext: str, db: AsyncSession) -> User | None:
    """Used by MCP auth middleware. Returns the User if the key is valid + active."""
    digest = hashlib.sha256(plaintext.encode()).hexdigest()
    res = await db.execute(
        select(ApiKey).where(ApiKey.key_hash == digest, ApiKey.revoked_at.is_(None))
    )
    key = res.scalar_one_or_none()
    if not key:
        return None
    key.last_used_at = datetime.now(UTC)
    await db.commit()
    return await db.get(User, key.user_id)
