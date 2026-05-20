"""JWT helpers — access (15min) and refresh (7d) tokens."""
from __future__ import annotations

from datetime import UTC, datetime, timedelta
from uuid import UUID

import jwt
from fastapi import HTTPException, status

from app.config import settings


def _create_token(subject: str, expires_delta: timedelta, kind: str) -> str:
    now = datetime.now(UTC)
    payload = {
        "sub": subject,
        "iat": int(now.timestamp()),
        "exp": int((now + expires_delta).timestamp()),
        "kind": kind,
    }
    return jwt.encode(payload, settings.JWT_SECRET_KEY, algorithm=settings.JWT_ALGORITHM)


def create_access_token(user_id: UUID | str) -> str:
    return _create_token(
        str(user_id),
        timedelta(minutes=settings.JWT_ACCESS_TOKEN_EXPIRE_MINUTES),
        kind="access",
    )


def create_refresh_token(user_id: UUID | str) -> str:
    return _create_token(
        str(user_id),
        timedelta(days=settings.JWT_REFRESH_TOKEN_EXPIRE_DAYS),
        kind="refresh",
    )


def decode_token(token: str, *, expected_kind: str = "access") -> dict:
    try:
        payload = jwt.decode(
            token, settings.JWT_SECRET_KEY, algorithms=[settings.JWT_ALGORITHM]
        )
    except jwt.ExpiredSignatureError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Token expired") from exc
    except jwt.InvalidTokenError as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid token") from exc

    if payload.get("kind") != expected_kind:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Wrong token kind")
    return payload
