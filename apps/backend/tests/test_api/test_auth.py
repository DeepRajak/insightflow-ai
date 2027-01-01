"""Signing up, signing in with a password or Google, sessions and signing out."""
from __future__ import annotations

import json
import threading
import time
import uuid
from datetime import UTC, datetime

import bcrypt
import httpx
import jwt
import pytest
from sqlalchemy import select

from app.config import settings
from app.models import ApiKey, AuditEvent, Dataset, User, Workspace
from app.services import google_auth
from app.utils import token_blocklist
from tests.test_api.google_fake import CLIENT_ID, CLIENT_SECRET, FakeGoogle

GOOD = "validpassword123"
NO_MATCH = (
    "That email and password do not match. If you have used Google with this address, continue with Google."
)


def _email(label: str = "ada") -> str:
    return f"{label}-{uuid.uuid4().hex[:8]}@example.com"


def _bearer(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


@pytest.fixture
def google(monkeypatch) -> FakeGoogle:
    return FakeGoogle(monkeypatch)


@pytest.fixture
def register(anon_client):
    async def _register(email: str | None = None, password: str = GOOD) -> dict:
        email = email or _email()
        res = await anon_client.post(
            "/api/auth/register", json={"name": "Ada", "email": email, "password": password}
        )
        assert res.status_code == 201, res.text
        return {**res.json(), "email": email}

    return _register


@pytest.fixture
def renew(anon_client):
    async def _renew(refresh_token: str) -> httpx.Response:
        return await anon_client.post("/api/auth/refresh", json={"refresh_token": refresh_token})

    return _renew


# ── Sign up ───────────────────────────────────────────────────────────


async def test_register_creates_user_and_returns_tokens(anon_client, register):
    made = await register()
    assert made["token_type"] == "bearer"
    me = (await anon_client.get("/api/auth/me", headers=_bearer(made))).json()
    assert me["email"] == made["email"] and me["name"] == "Ada"
    assert me["has_password"] is True and me["email_verified"] is False


async def test_register_rejects_an_address_in_use(anon_client, register):
    made = await register()
    body = {"name": "X", "email": made["email"].upper(), "password": GOOD}
    res = await anon_client.post("/api/auth/register", json=body)
    assert res.status_code == 409 and "Sign in instead" in res.json()["detail"]


async def test_two_sign_ups_at_the_same_moment(anon_client, register, monkeypatch):
    made = await register()

    async def nobody_yet(db, email):
        return None

    monkeypatch.setattr("app.api.auth.get_user_by_email", nobody_yet)
    body = {"name": "X", "email": made["email"], "password": GOOD}
    assert (await anon_client.post("/api/auth/register", json=body)).status_code == 409


@pytest.mark.parametrize(("password", "says"), [
    ("short", "at least 8"),
    ("x" * 73, "too long"),
    ("😀" * 19, "too long"),  # 19 characters, 76 bytes
    ("with\0a nul inside", "cannot be used"),
    ("with \ud800 half a letter", "cannot be used"),
])
async def test_a_password_that_cannot_work_is_refused_in_plain_words(anon_client, password, says):
    body = json.dumps({"name": "Ada", "email": _email(), "password": password})
    res = await anon_client.post("/api/auth/register", content=body, headers={"Content-Type": "application/json"})
    assert res.status_code == 422
    problem = res.json()["detail"][0]
    assert says in problem["msg"]
    assert set(problem) == {"type", "loc", "msg"}  # FastAPI's own answer would repeat the password


async def test_72_bytes_is_fine(anon_client, register):
    made = await register(password="é" * 36)
    res = await anon_client.post("/api/auth/login", json={"email": made["email"], "password": "é" * 36})
    assert res.status_code == 200


@pytest.mark.parametrize(("field", "value", "says"), [
    ("email", "nobody", "full email address"), ("name", "  ", "Enter a name"),
    ("name", "a\0b", "cannot be used"), ("name", "a" * 121, "at most 120"),
])
async def test_other_bad_input_reads_well(anon_client, field, value, says):
    body = {"name": "Ada", "email": _email(), "password": GOOD, field: value}
    res = await anon_client.post("/api/auth/register", json=body)
    assert res.status_code == 422 and says in res.json()["detail"][0]["msg"]


# ── Sign in with a password ───────────────────────────────────────────


async def test_login(anon_client, register):
    made = await register()
    res = await anon_client.post("/api/auth/login", json={"email": made["email"].upper(), "password": GOOD})
    assert res.status_code == 200 and res.json()["refresh_token"]


@pytest.mark.parametrize("password", ["WRONG", "", "x" * 5000, "a\0b", GOOD + "\0", "\ud800"])
async def test_a_wrong_password_and_no_account_look_the_same(anon_client, register, password):
    made = await register()
    answers = []
    for email in (made["email"], _email("nobody")):
        res = await anon_client.post(
            "/api/auth/login", content=json.dumps({"email": email, "password": password}),
            headers={"Content-Type": "application/json"},
        )
        answers.append((res.status_code, res.json()))
    assert answers == [(401, {"detail": NO_MATCH})] * 2


async def test_both_take_one_check_away_from_the_event_loop(anon_client, register, monkeypatch):
    made, real, threads = await register(), bcrypt.checkpw, []

    def spy(data, hashed):
        threads.append((threading.current_thread().name, hashed[:7]))
        return real(data, hashed)

    monkeypatch.setattr(bcrypt, "checkpw", spy)
    for email in (made["email"], _email("nobody")):
        await anon_client.post("/api/auth/login", json={"email": email, "password": "wrong"})
    assert len(threads) == 2 and all(name.startswith("password") for name, _ in threads)
    assert threads[0][1] == threads[1][1] == b"$2b$12$"  # the same cost, so the same time


@pytest.mark.parametrize(("password", "stored"), [
    ("an older password", "$2b$04$tRd0R2t6tFGm29S9gOEQHOkwx7odVEOnWVxXkH/Da1nw5hhFGdPR6"),
    ("x" * 80, "$2b$04$zIIU3BGtjN/kASrB8N3EFeZLICdpMW4ov7ezj709JRG.rxZ0ltKP2"),  # was cut at 72 bytes
])
async def test_passwords_stored_by_the_older_version_still_work(anon_client, db, test_user, password, stored):
    test_user.password = stored
    await db.commit()
    res = await anon_client.post("/api/auth/login", json={"email": test_user.email, "password": password})
    assert res.status_code == 200


async def test_me_needs_a_token(anon_client):
    assert (await anon_client.get("/api/auth/me")).status_code == 401
    assert (await anon_client.get("/api/auth/me", headers={"Authorization": "Bearer x.y.z"})).status_code == 401


async def test_me_never_shows_the_password(client, test_user):
    body = (await client.get("/api/auth/me")).json()
    assert set(body) == {
        "id", "name", "email", "provider", "plan", "created_at", "has_password", "email_verified",
        "ends_at",
    }


# ── Sign in with Google ───────────────────────────────────────────────


async def test_google_code_opens_an_account_once(anon_client, google, db):
    email = _email("grace")
    res = await anon_client.post("/api/auth/google", json={"code": email})
    assert res.status_code == 200, res.text
    assert google.asked == [{
        "code": email, "client_id": CLIENT_ID, "client_secret": CLIENT_SECRET,
        "redirect_uri": "postmessage", "grant_type": "authorization_code",
    }]
    me = (await anon_client.get("/api/auth/me", headers=_bearer(res.json()))).json()
    assert (me["name"], me["provider"], me["has_password"], me["email_verified"]) == (
        "Ada Lovelace", "google", False, True)
    assert (await anon_client.post("/api/auth/google", json={"code": email})).status_code == 200
    assert len((await db.execute(select(User).where(User.email == email))).all()) == 1
    assert google.key_downloads == 1  # Google said the keys are good for an hour


async def test_google_id_token_still_works(anon_client, google):
    res = await anon_client.post("/api/auth/google", json={"credential": google.token(_email())})
    assert res.status_code == 200 and google.asked == []


@pytest.mark.parametrize("body", [{}, {"code": "a", "credential": "b"}, {"code": ""}])
async def test_google_wants_exactly_one_of_the_two(anon_client, google, body):
    assert (await anon_client.post("/api/auth/google", json=body)).status_code == 422


async def test_options_offer_only_what_works(anon_client, google, monkeypatch):
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    assert (await anon_client.get("/api/auth/options")).json() == {
        "google_client_id": CLIENT_ID, "email_reset": False}
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", None)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(settings, "EMAIL_FROM", "InsightFlow <hello@example.com>")
    assert (await anon_client.get("/api/auth/options")).json() == {"google_client_id": None, "email_reset": True}


async def test_google_not_set_up(anon_client, google, monkeypatch):
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_SECRET", None)
    assert (await anon_client.post("/api/auth/google", json={"code": "c"})).status_code == 503
    monkeypatch.setattr(settings, "GOOGLE_CLIENT_ID", None)
    res = await anon_client.post("/api/auth/google", json={"credential": "x"})
    assert res.status_code == 503 and "not set up" in res.json()["detail"]


def _no_answer(*_):
    raise httpx.ConnectError("connection to oauth2.googleapis.com refused")


@pytest.mark.parametrize(("answer", "status"), [
    (lambda f: httpx.Response(400, json={"error": "invalid_grant", "error_description": "LEAK"}), 401),
    (lambda f: httpx.Response(200, json={"access_token": "LEAK"}), 401),
    (lambda f: httpx.Response(401, json={"error": "invalid_client", "error_description": "LEAK"}), 503),
    (lambda f: httpx.Response(500, text="<html>LEAK</html>"), 503),
    (lambda f: httpx.Response(503, json={"error": "LEAK"}), 503),
    (_no_answer, 503),
])
async def test_google_refusals_say_what_to_do_and_leak_nothing(anon_client, google, caplog, answer, status):
    google.answer = answer
    res = await anon_client.post("/api/auth/google", json={"code": "the-secret-code"})
    assert res.status_code == status
    assert res.json()["detail"].endswith((".", "password instead."))
    for word in ("LEAK", "invalid_grant", "oauth2"):
        assert word not in res.text
    for secret in ("the-secret-code", CLIENT_SECRET):
        assert secret not in caplog.text + res.text


@pytest.mark.parametrize("claims", [
    {"aud": "someone-else.apps.googleusercontent.com"}, {"iss": "https://evil.example"},
    {"exp": 1_700_000_000, "iat": 1_699_990_000}, {"signed_by": "someone else"}, {"email_verified": False},
])
async def test_google_tokens_are_checked(anon_client, google, caplog, claims):
    token = google.token(_email(), **claims)
    res = await anon_client.post("/api/auth/google", json={"credential": token})
    assert res.status_code == 401
    assert token.split(".")[1][:40] not in caplog.text and "Token" not in res.text


async def test_google_keys_out_of_reach(anon_client, google):
    google.keys = _no_answer
    res = await anon_client.post("/api/auth/google", json={"credential": google.token(_email())})
    assert res.status_code == 503 and "not answering" in res.json()["detail"]


async def test_google_ends_what_a_stranger_set_up_on_your_address(anon_client, google, register, renew, db):
    """Someone registers an address that is not theirs, and waits for its owner to arrive."""
    stranger = await register()
    user = await db.scalar(select(User).where(User.email == stranger["email"]))
    workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    db.add(Dataset(workspace_id=workspace.id, user_id=user.id, name="Kept", source_type="csv"))
    await db.commit()
    key = (await anon_client.post("/api/api-keys", json={"name": "k"}, headers=_bearer(stranger))).json()

    owner = (await anon_client.post("/api/auth/google", json={"code": stranger["email"]})).json()

    login = await anon_client.post("/api/auth/login", json={"email": stranger["email"], "password": GOOD})
    assert login.status_code == 401 and login.json()["detail"] == NO_MATCH  # the way back in
    assert (await anon_client.get("/api/auth/me", headers=_bearer(stranger))).status_code == 401
    assert (await renew(stranger["refresh_token"])).status_code == 401
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}
    bearer = {"Authorization": f"Bearer {key['plaintext']}"}
    assert (await anon_client.post("/api/mcp", json=ping, headers=bearer)).status_code == 401
    me = (await anon_client.get("/api/auth/me", headers=_bearer(owner))).json()
    assert me["id"] == str(user.id) and me["email_verified"] and not me["has_password"]
    sources = (await anon_client.get("/api/sources", headers=_bearer(owner))).json()
    assert [d["name"] for d in sources] == ["Kept"]
    actions = (await db.execute(select(AuditEvent.action))).scalars().all()
    assert "auth.password_removed" in actions
    # They are told once, and told where to look: the stranger may have invited people.
    assert "no longer works" in owner["notice"] and "Team page" in owner["notice"]
    again = (await anon_client.post("/api/auth/google", json={"code": stranger["email"]})).json()
    assert again["notice"] is None


async def test_google_leaves_a_confirmed_account_alone(anon_client, google, register, db):
    made = await register()
    user = await db.scalar(select(User).where(User.email == made["email"]))
    user.email_verified_at = datetime.now(UTC)
    db.add(ApiKey(user_id=user.id, name="k", key_hash="h", prefix="ifk_"))
    await db.commit()
    signed_in = await anon_client.post("/api/auth/google", json={"code": made["email"]})
    assert signed_in.status_code == 200 and signed_in.json()["notice"] is None
    login = await anon_client.post("/api/auth/login", json={"email": made["email"], "password": GOOD})
    assert login.status_code == 200
    assert (await anon_client.get("/api/auth/me", headers=_bearer(made))).status_code == 200
    assert await db.scalar(select(ApiKey.revoked_at)) is None


async def test_a_google_account_and_no_account_get_the_same_answer(anon_client, google):
    email = _email("grace")
    await anon_client.post("/api/auth/google", json={"code": email})
    answers = []
    for address in (email, _email("nobody")):
        res = await anon_client.post("/api/auth/login", json={"email": address, "password": GOOD})
        answers.append((res.status_code, res.json()))
    assert answers == [(401, {"detail": NO_MATCH})] * 2


async def test_two_first_google_sign_ins_at_once(google, db, monkeypatch):
    from app.services import account_service, auth_service

    person = google_auth.GooglePerson(email=_email(), name="Ada")
    first, _ = await account_service.sign_in_with_google(db, person)
    first_id, real, calls = first.id, auth_service.get_user_by_email, []

    async def late(session, email):
        calls.append(email)
        return None if len(calls) == 1 else await real(session, email)

    monkeypatch.setattr(auth_service, "get_user_by_email", late)
    assert (await account_service.sign_in_with_google(db, person))[0].id == first_id


# ── Sessions ──────────────────────────────────────────────────────────


async def test_refresh_tokens_work_once_with_a_short_grace(anon_client, register, renew, monkeypatch):
    made = await register()
    first, second = await renew(made["refresh_token"]), await renew(made["refresh_token"])
    assert first.status_code == second.status_code == 200  # two tabs at the same moment
    issued = {made["refresh_token"], first.json()["refresh_token"], second.json()["refresh_token"]}
    assert len(issued) == 3  # all made within the same second

    later = time.time() + token_blocklist.GRACE_SECONDS + 2
    monkeypatch.setattr(token_blocklist.time, "time", lambda: later)
    res = await renew(made["refresh_token"])
    assert res.status_code == 401 and "Sign in again" in res.json()["detail"]
    # It may have been copied, so whoever holds the newer ones has to sign in too.
    assert (await renew(first.json()["refresh_token"])).status_code == 401


async def test_the_newest_refresh_token_keeps_working(register, renew):
    token = (await register())["refresh_token"]
    for _ in range(4):
        res = await renew(token)
        assert res.status_code == 200
        token = res.json()["refresh_token"]


async def test_tokens_from_before_this_version(anon_client, register, renew):
    made = await register()
    old = {}
    for kind in ("access", "refresh"):
        claims = jwt.decode(made[f"{kind}_token"], options={"verify_signature": False})
        plain = {k: claims[k] for k in ("sub", "iat", "exp", "kind")}
        old[kind] = jwt.encode(plain, settings.JWT_SECRET_KEY, algorithm="HS256")
    headers = {"Authorization": f"Bearer {old['access']}"}
    assert (await anon_client.get("/api/auth/me", headers=headers)).status_code == 200
    assert (await renew(old["refresh"])).status_code == 200
    await anon_client.post("/api/auth/logout", json={"refresh_token": old["refresh"]})
    assert (await renew(old["refresh"])).status_code == 401


async def test_only_a_refresh_token_can_be_refreshed(register, renew):
    made = await register()
    assert (await renew(made["access_token"])).status_code == 401
    assert (await renew("nonsense")).status_code == 401


async def test_sign_out_needs_no_access_token_and_ends_the_whole_session(anon_client, register, renew):
    made = await register()
    newer = (await renew(made["refresh_token"])).json()
    res = await anon_client.post("/api/auth/logout", json={"refresh_token": made["refresh_token"]})
    assert res.status_code == 200
    for token in (made["refresh_token"], newer["refresh_token"]):
        assert (await renew(token)).status_code == 401
    other = await anon_client.post("/api/auth/login", json={"email": made["email"], "password": GOOD})
    assert (await renew(other.json()["refresh_token"])).status_code == 200  # another device stays signed in
    for junk in ("", "nonsense"):
        assert (await anon_client.post("/api/auth/logout", json={"refresh_token": junk})).status_code == 200


async def test_the_list_of_used_tokens_stays_small(monkeypatch):
    """One browser left refreshing for a week must not fill the memory everybody shares."""
    monkeypatch.setattr(token_blocklist, "_MOST", 100, raising=False)
    monkeypatch.setattr(token_blocklist, "_seen", {})
    now = int(time.time())
    await token_blocklist.end_session("signed-out")
    for i in range(300):
        assert await token_blocklist.spend("s", f"t{i}", now + 7 * 86_400)
    assert len(token_blocklist._seen) <= 100
    assert not await token_blocklist.spend("signed-out", "t", now + 60)  # they never push out a sign-out


# ── With Redis ────────────────────────────────────────────────────────


class FakeRedis:
    def __init__(self):
        self.kept, self.queued = {}, []

    def pipeline(self, transaction=False):
        self.queued = []
        return self

    def execute_command(self, name, key, value=None, *options):
        self.queued.append((name, key, value, options))

    async def execute(self):
        out = []
        for name, key, value, options in self.queued:
            if name == "SET":
                stored = "NX" not in options or key not in self.kept
                if stored:
                    self.kept[key] = str(value)
                out.append(stored or None)
            else:
                out.append(int(key in self.kept) if name == "EXISTS" else self.kept.get(key))
        return out


async def test_redis_remembers_across_a_restart(anon_client, register, renew, monkeypatch):
    monkeypatch.setattr(token_blocklist, "_IN_MEMORY", False)
    monkeypatch.setattr(token_blocklist, "_redis", FakeRedis())
    used, ended = await register(), await register()
    assert (await renew(used["refresh_token"])).status_code == 200
    await anon_client.post("/api/auth/logout", json={"refresh_token": ended["refresh_token"]})
    token_blocklist._seen.clear()  # the restart
    assert (await renew(ended["refresh_token"])).status_code == 401
    later = time.time() + token_blocklist.GRACE_SECONDS + 2
    monkeypatch.setattr(token_blocklist.time, "time", lambda: later)
    assert (await renew(used["refresh_token"])).status_code == 401


async def test_nothing_breaks_or_hangs_while_redis_is_down(anon_client, register, renew, monkeypatch):
    class Silent(FakeRedis):
        async def execute(self):
            import asyncio
            await asyncio.sleep(60)

    monkeypatch.setattr(token_blocklist, "_IN_MEMORY", False)
    monkeypatch.setattr(token_blocklist, "_redis", Silent())
    monkeypatch.setattr(token_blocklist, "_TIMEOUT", 0.05)
    started = time.monotonic()
    made = await register()
    assert (await anon_client.post(
        "/api/auth/login", json={"email": made["email"], "password": GOOD})).status_code == 200
    newer = await renew(made["refresh_token"])
    assert newer.status_code == 200
    out = await anon_client.post("/api/auth/logout", json={"refresh_token": newer.json()["refresh_token"]})
    assert out.status_code == 200
    assert (await renew(newer.json()["refresh_token"])).status_code == 401  # this server still knows
    assert time.monotonic() - started < 15


def test_redis_gets_short_timeouts(monkeypatch):
    monkeypatch.setattr(token_blocklist, "_IN_MEMORY", False)
    monkeypatch.setattr(token_blocklist, "_redis", None)
    monkeypatch.setattr(settings, "REDIS_URL", "redis://127.0.0.1:1/0")
    options = token_blocklist.redis_client().connection_pool.connection_kwargs
    assert options["socket_connect_timeout"] <= 2 and options["socket_timeout"] <= 2
