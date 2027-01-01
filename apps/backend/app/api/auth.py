"""Accounts: sign up, sign in, the demo, sessions, passwords, and deleting an account.

A wrong password here is 401 only when signing in. Elsewhere it is 400, because the site
takes a 401 as "the session has ended".
"""

from functools import partial

from fastapi import APIRouter, BackgroundTasks, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.api.common import after_answer
from app.database.session import get_db
from app.dependencies import get_current_user
from app.middleware.rate_limit import (
    client_address,
    count_reset,
    count_sign_in,
    limiter,
    remember_address,
)
from app.models.user import User
from app.schemas.auth import (
    DeleteAccountRequest,
    ForgotRequest,
    ForgotResponse,
    GoogleSignInRequest,
    KeepRequest,
    LoginRequest,
    OptionsResponse,
    PasswordChange,
    ProfileChange,
    RefreshRequest,
    RegisterRequest,
    ResetRequest,
    TokenResponse,
    UserResponse,
)
from app.services import account_service, delivery_service, google_auth, guest_service
from app.services.auth_service import (
    EmailTaken,
    address_confirmed,
    authenticate_user,
    create_user,
    get_user_by_email,
    get_user_by_id,
    is_guest,
)
from app.utils.jwt import (
    SESSION_ENDED,
    bearer_token,
    create_access_token,
    create_refresh_token,
    decode_token,
    fresh_from_google,
    read_token,
)
from app.utils.security import verify_password
from app.utils.token_blocklist import end_session, spend
from app.workers import eda_worker

router = APIRouter()

# One sentence for every failed sign-in. It names Google in each case, so it helps someone whose
# password ended when they used Google and still does not tell which addresses have an account.
NO_MATCH = (
    "That email and password do not match. If you have used Google with this address, continue with Google."
)


def _what_ended(ended: list[str], *, new_password: bool) -> str | None:
    """Shown once, to whoever owns the address. It may have been their own account or a stranger's: we
    cannot tell, so everything ended, and it says what and how to get it back.
    """
    if ended == ["API keys"]:  # the address was confirmed, so nothing else had to end
        return account_service.KEYS_ENDED
    others = ended[1:]
    if not ended or new_password and not others:
        return None
    text = "This address had not been confirmed before." if new_password else (
        "The old password for this address was never confirmed, so it no longer works. You can set a new one in Settings."
    )
    if others:
        listed = ", ".join(others[:-1]) + " and " + others[-1] if len(others) > 1 else others[0]
        text += (
            f" In case someone else had set up this account, this ended too: {listed}. "
            "What was yours can be set up again. Invite people on the Team page."
        )
    return text


def _tokens_for(user: User, *, session_id: str | None = None, via_google: bool = False) -> TokenResponse:
    return TokenResponse(
        access_token=create_access_token(user.id, user.token_version, via_google=via_google),
        refresh_token=create_refresh_token(user.id, user.token_version, session_id),
    )


def _me(user: User) -> UserResponse:
    return UserResponse(
        id=user.id, name=user.name, email=user.email, provider=user.provider, plan=user.plan,
        created_at=user.created_at, has_password=user.password is not None,
        email_verified=address_confirmed(user), ends_at=guest_service.ends_at(user),
    )


# ── Signing in ────────────────────────────────────────────────────────


@router.get("/options", response_model=OptionsResponse)
async def options() -> OptionsResponse:
    """What this server can do, so the forms offer only that."""
    return OptionsResponse(
        google_client_id=google_auth.client_id(), email_reset=delivery_service.email_ready()
    )


@router.post("/register", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("10/minute;40/hour", key_func=client_address)
async def register(
    request: Request, payload: RegisterRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    taken = HTTPException(status.HTTP_409_CONFLICT, "There is already an account with that email. Sign in instead.")
    if await get_user_by_email(db, payload.email):
        raise taken
    try:
        user = await create_user(db, name=payload.name, email=payload.email, password=payload.password)
    except EmailTaken as exc:
        raise taken from exc
    remember_address(request, user.email)
    return _tokens_for(user)


@router.post("/login", response_model=TokenResponse)
@limiter.limit("10/minute", key_func=client_address)
async def login(request: Request, payload: LoginRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    count_sign_in(request, payload.email)
    user = await authenticate_user(db, payload.email, payload.password)
    if not user:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, NO_MATCH)
    remember_address(request, user.email)
    await account_service.log(db, user, "auth.sign_in", "password")
    await db.commit()
    return _tokens_for(user)


@router.post("/google", response_model=TokenResponse)
@limiter.limit("10/minute", key_func=client_address)
async def google_sign_in(
    request: Request, payload: GoogleSignInRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    """Sign in, or sign up, with a code or an ID token from Google."""
    try:
        person = await google_auth.who_is(code=payload.code, credential=payload.credential)
    except google_auth.GoogleRefused as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    except google_auth.GoogleUnavailable as exc:
        raise HTTPException(status.HTTP_503_SERVICE_UNAVAILABLE, str(exc)) from exc
    if person.email.lower().endswith(f"@{guest_service.DOMAIN}"):  # cannot happen, and would open someone's demo
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, "Google sign-in does not work for this address.")
    user, ended = await account_service.sign_in_with_google(db, person)
    remember_address(request, user.email)
    tokens = _tokens_for(user, via_google=True)
    tokens.notice = _what_ended(ended, new_password=False)
    return tokens


# ── The demo ──────────────────────────────────────────────────────────


@router.post("/guest", response_model=TokenResponse, status_code=status.HTTP_201_CREATED)
@limiter.limit("5/hour;12/day", key_func=client_address)
async def open_demo(
    request: Request, background: BackgroundTasks, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    """A temporary account with the made-up shop in it, which is already loading when this answers."""
    try:
        user, dataset, make_room = await guest_service.open_demo(db)
    except guest_service.DemosFull as exc:
        raise HTTPException(status.HTTP_429_TOO_MANY_REQUESTS, str(exc)) from exc
    if dataset:
        eda_worker.claim(str(dataset.id))
        after_answer(background, db, guest_service.load_shop, str(dataset.id))
    after_answer(background, db, guest_service.remove_ended, make_room)  # after the load, which someone is waiting for
    return _tokens_for(user)


@router.post("/keep", response_model=TokenResponse)
@limiter.limit("10/minute")
async def keep_demo(
    request: Request, payload: KeepRequest,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Turn this demo into an account. Everything in it stays, and every older session ends."""
    if not is_guest(user):
        raise HTTPException(status.HTTP_409_CONFLICT, "This is an account already, so everything in it is kept.")
    taken = HTTPException(
        status.HTTP_409_CONFLICT,
        "There is already an account with that email, and a demo cannot be added to it. Use another address.",
    )
    if await get_user_by_email(db, payload.email):
        raise taken
    try:
        await guest_service.keep(db, user, name=payload.name, email=payload.email, password=payload.password)
    except EmailTaken as exc:
        raise taken from exc
    except guest_service.DemoOver as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    remember_address(request, user.email)
    return _tokens_for(user)


# ── Sessions ──────────────────────────────────────────────────────────


@router.post("/refresh", response_model=TokenResponse)
@limiter.limit("60/minute", key_func=client_address)
async def refresh(request: Request, payload: RefreshRequest, db: AsyncSession = Depends(get_db)) -> TokenResponse:
    claims = decode_token(payload.refresh_token, expected_kind="refresh")
    user = await get_user_by_id(db, claims["sub"])
    current = user is not None and claims.get("ver", 0) == (user.token_version or 0)
    if not current or not await spend(claims["sid"], claims["jti"], claims["exp"]):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, SESSION_ENDED)
    if guest_service.is_over(user):
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, guest_service.ENDED)
    return _tokens_for(user, session_id=claims["sid"])


@router.post("/logout")
async def logout(payload: RefreshRequest) -> dict[str, str]:
    """Needs only the refresh token: by the time someone signs out, the access token is often old."""
    claims = read_token(payload.refresh_token, "refresh")
    if claims:
        await end_session(claims["sid"])
    return {"status": "logged_out"}


# ── The account ───────────────────────────────────────────────────────


@router.get("/me", response_model=UserResponse)
async def me(user: User = Depends(get_current_user)) -> UserResponse:
    return _me(user)


@router.patch("/me", response_model=UserResponse)
async def change_name(
    payload: ProfileChange, user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db)
) -> UserResponse:
    user.name = payload.name
    await db.commit()
    return _me(user)


@router.delete("/me")
@limiter.limit("10/minute")
async def delete_me(
    request: Request, payload: DeleteAccountRequest, background: BackgroundTasks,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    if payload.confirm_email.strip().lower() != user.email:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, f"Type {user.email} to confirm.")
    if user.password:
        if not payload.password:
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "Enter your password to delete the account.")
        if not await verify_password(payload.password, user.password):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is not your password.")
    try:
        files = await account_service.delete_account(db, user)
    except account_service.StillShared as exc:
        raise HTTPException(status.HTTP_409_CONFLICT, str(exc)) from exc
    after_answer(background, db, account_service.remove_files, files)
    return {"status": "deleted"}


# ── Passwords ─────────────────────────────────────────────────────────


@router.put("/password", response_model=TokenResponse)
@limiter.limit("10/minute")
async def set_password(
    request: Request, payload: PasswordChange,
    user: User = Depends(get_current_user), db: AsyncSession = Depends(get_db),
) -> TokenResponse:
    """Change the password, or set the first one. Every other session and every API key ends."""
    if user.password and payload.current_password is not None:
        if not await verify_password(payload.current_password, user.password):
            raise HTTPException(status.HTTP_400_BAD_REQUEST, "That is not your current password.")
    elif not fresh_from_google(bearer_token(request.headers.get("authorization"))):
        raise HTTPException(
            status.HTTP_400_BAD_REQUEST,
            "Enter your current password." if user.password else
            "Sign out and sign in with Google again, then set the password within ten minutes.",
        )
    try:
        keys = await account_service.set_password(db, user, payload.new_password)
    except account_service.AccountChanged as exc:
        raise HTTPException(status.HTTP_401_UNAUTHORIZED, str(exc)) from exc
    tokens = _tokens_for(user)
    tokens.notice = account_service.KEYS_ENDED if keys else None
    return tokens


@router.post("/password/forgot", response_model=ForgotResponse)
@limiter.limit("5/minute;20/hour", key_func=client_address)
async def forgot_password(
    request: Request, payload: ForgotRequest, background: BackgroundTasks, db: AsyncSession = Depends(get_db)
) -> ForgotResponse:
    """The same answer whether or not the address has an account."""
    count_reset(payload.email)
    ready = delivery_service.email_ready()
    user = await get_user_by_email(db, payload.email)
    if ready and user and not is_guest(user):
        after_answer(background, db, partial(account_service.send_reset, **account_service.reset_email_for(user)))
    return ForgotResponse(email_reset=ready)


@router.post("/password/reset", response_model=TokenResponse)
@limiter.limit("10/minute", key_func=client_address)
async def reset_password(
    request: Request, payload: ResetRequest, db: AsyncSession = Depends(get_db)
) -> TokenResponse:
    try:
        user, ended = await account_service.reset_password(db, payload.token, payload.new_password)
    except account_service.ResetRefused as exc:
        raise HTTPException(status.HTTP_400_BAD_REQUEST, str(exc)) from exc
    tokens = _tokens_for(user)
    tokens.notice = _what_ended(ended, new_password=True)
    return tokens
