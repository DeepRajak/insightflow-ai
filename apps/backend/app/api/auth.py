"""Auth endpoints: register, login, refresh, me, logout."""
from __future__ import annotations

import uuid

from fastapi import APIRouter, Depends, HTTPException, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.config import settings
from app.schemas.auth import (
    GoogleSignInRequest,
    LoginRequest,
    RefreshRequest,
    RegisterRequest,
    TokenResponse,
    UserResponse,
)
from app.services.auth_service import (
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
)
from app.utils.jwt import create_access_token, create_refresh_token, decode_token
from app.utils.token_blocklist import is_revoked, revoke

router = APIRouter()


def _tokens_for(user_id: uuid.UUID) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user_id),
        refresh_token=create_refresh_token(user_id),
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
async def register(payload: RegisterRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    existing = await get_user_by_email(db, payload.email)
    if existing:
        raise HTTPException(status.HTTP_409_CONFLICT, "Email already registered")
    user = await create_user(
        db, name=payload.name, email=payload.email, password=payload.password
    )
    return _tokens_for(user.id)


@router.post("/login", response_model=TokenResponse)
async def login(payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    user = await authenticate_user(db, payload.email, payload.password)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Invalid email or password")
    return _tokens_for(user.id)


@router.post("/google", response_model=TokenResponse)
async def google_sign_in(
    payload: GoogleSignInRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    """Verify a Google ID-token and sign the user in (find-or-create).

    Flow: frontend renders <GoogleLogin>, user authenticates, Google returns a
    JWT `credential`. We verify its signature + audience against GOOGLE_CLIENT_ID,
    then mint our own access/refresh tokens.
    """
    if not settings.GOOGLE_CLIENT_ID:
        raise HTTPException(
            status.HTTP_503_SERVICE_UNAVAILABLE,
            "Google sign-in is not configured on the server. Set GOOGLE_CLIENT_ID.",
        )

    # Imports kept local so the optional dep doesn't crash module load
    from google.auth.transport import requests as g_requests
    from google.oauth2 import id_token

    try:
        idinfo = id_token.verify_oauth2_token(
            payload.credential,
            g_requests.Request(),
            settings.GOOGLE_CLIENT_ID,
            clock_skew_in_seconds=10,
        )
    except ValueError as exc:
        raise HTTPException(
            status.HTTP_401_UNAUTHORIZED, f"Invalid Google credential: {exc}"
        ) from exc

    email = (idinfo.get("email") or "").lower()
    if not email or not idinfo.get("email_verified"):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google account email not verified")
    name = idinfo.get("name") or email.split("@")[0]

    user = await get_user_by_email(db, email)
    if user is None:
        user = await create_user(
            db, name=name, email=email, password=None, provider="google"
        )
    elif user.provider != "google" and not user.password:
        # Existing OAuth-only user from another provider — accept and update.
        user.provider = "google"
        await db.commit()

    return _tokens_for(user.id)


@router.post("/refresh", response_model=TokenResponse)
async def refresh(payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    if await is_revoked(payload.refresh_token):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Refresh token revoked")
    decoded = decode_token(payload.refresh_token, expected_kind="refresh")
    user_id = uuid.UUID(decoded["sub"])
    user = await get_user_by_id(db, user_id)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "User not found")
    return _tokens_for(user.id)


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> UserResponse:
    return UserResponse.model_validate(user)


@router.post("/logout")
async def logout(
    payload: RefreshRequest,
    user: User = Depends(get_current_user),
) -> dict:
    """Add the refresh-token to the Redis blocklist for its remaining lifetime."""
    try:
        decoded = decode_token(payload.refresh_token, expected_kind="refresh")
        await revoke(payload.refresh_token, expires_at_epoch=int(decoded["exp"]))
    except HTTPException:
        pass
    return {"status": "logged_out"}
