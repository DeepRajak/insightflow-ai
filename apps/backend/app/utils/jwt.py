"""Signed tokens: access (15 minutes), refresh (7 days) and password reset (1 hour).

Access and refresh tokens carry the account's token_version. Raising it in the database
ends every session of that person. Tokens made before this existed carry none and count as 0.
"""
from __future__ import annotations

import hashlib
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any

import jwt
from fastapi import HTTPException, status

from app.config import settings

RESET_LIFETIME = timedelta(hours=1)
GOOGLE_PROOF_SECONDS = 600
SESSION_ENDED = "Your session has ended. Sign in again."


def _create_token(user_id: uuid.UUID | str, kind: str, lifetime: timedelta, **claims: Any) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": str(user_id),
        "iat": int(now.timestamp()),
        "exp": int((now + lifetime).timestamp()),
        "kind": kind,
        **claims,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_access_token(
    user_id: uuid.UUID | str, version: int | None = 0, *, via_google: bool = False
) -> str:
    """`via_google` is for the sign-in itself and never for a renewal, see `fresh_from_google`."""
    lifetime = timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES)
    extra = {"via": "google"} if via_google else {}
    return _create_token(user_id, "access", lifetime, ver=version or 0, **extra)


def create_refresh_token(
    user_id: uuid.UUID | str, version: int | None = 0, session_id: str | None = None
) -> str:
    """`session_id` stays the same from one renewal to the next, so signing out ends them all."""
    lifetime = timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS)
    return _create_token(
        user_id, "refresh", lifetime,
        ver=version or 0, jti=uuid.uuid4().hex, sid=session_id or uuid.uuid4().hex,
    )


def create_reset_token(user_id: uuid.UUID | str, state: str) -> str:
    """`state` describes the account as it is now. The link stops working once that changes."""
    return _create_token(user_id, "reset", RESET_LIFETIME, state=state)


def read_token(token: str, kind: str) -> dict[str, Any] | None:
    """What a valid token of this kind says, or None."""
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM],
            options={"require": ["sub", "exp"]},
        )
        payload["sub"] = uuid.UUID(payload["sub"])
    except (jwt.InvalidTokenError, ValueError):
        return None
    if payload.get("kind") != kind:
        return None
    if kind == "refresh":
        # Tokens from before sessions had a number are known by their own hash.
        own = hashlib.sha256(token.encode()).hexdigest()
        payload.setdefault("jti", own)
        payload.setdefault("sid", own)
    return payload


def decode_token(token: str, *, expected_kind: str = "access") -> dict[str, Any]:
    payload = read_token(token, expected_kind)
    if payload is None:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_ENDED)
    return payload


def bearer_token(authorization: str | None) -> str | None:
    scheme, _, token = (authorization or "").partition(" ")
    return token.strip() or None if scheme.lower() == "bearer" else None


def fresh_from_google(access_token: str | None) -> bool:
    """Whether this token came straight from a Google sign-in in the last ten minutes.

    That proves the address as well as an emailed link does, so it can stand in for a
    forgotten password.
    """
    payload = read_token(access_token or "", "access")
    if not payload or payload.get("via") != "google":
        return False
    return time.time() - payload.get("iat", 0) <= GOOGLE_PROOF_SECONDS
