"""Passwords, the reset link, and deleting an account.

The tables here enforce their foreign keys and have no ON DELETE rules, so a step that
leans on the database to tidy up fails, as an unexpected row would on Postgres.
"""
from __future__ import annotations

import json
import re
import time
import uuid
from datetime import UTC, datetime, timedelta

import jwt
import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import StaticPool
from sqlalchemy.schema import CreateTable

from app.config import settings
from app.models import (
    ApiKey,
    AuditEvent,
    Base,
    Dashboard,
    Dataset,
    DatasetSnapshot,
    DeliveryChannel,
    DocumentCheck,
    Goal,
    Insight,
    Investigation,
    Metric,
    Query,
    Report,
    ShareLink,
    User,
    Workspace,
    WorkspaceInvite,
    WorkspaceMember,
)
from app.services import account_service, auth_service, delivery_service, storage_service
from app.services.auth_service import create_user
from app.services.google_auth import GooglePerson
from app.utils import jwt as tokens
from app.utils.encryption import encrypt
from tests.test_api.google_fake import FakeGoogle

OLD, NEW = "testpassword123", "a new password 1"


@pytest_asyncio.fixture
async def test_engine():
    engine = create_async_engine(
        "sqlite+aiosqlite:///:memory:", connect_args={"check_same_thread": False}, poolclass=StaticPool,
    )
    async with engine.connect() as conn:
        await conn.exec_driver_sql("PRAGMA foreign_keys=ON")
        await conn.rollback()
        for table in Base.metadata.sorted_tables:
            ddl = str(CreateTable(table).compile(engine.sync_engine))
            await conn.exec_driver_sql(re.sub(r" ON DELETE (CASCADE|SET NULL)", "", ddl))
        await conn.commit()
        assert (await conn.exec_driver_sql("PRAGMA foreign_keys")).scalar() == 1
    yield engine
    await engine.dispose()


@pytest.fixture
def google(monkeypatch) -> FakeGoogle:
    return FakeGoogle(monkeypatch)


@pytest.fixture
def outbox(monkeypatch):
    """Emails that would have gone out."""
    sent = []

    async def post(url, *, content, headers, who):
        sent.append(json.loads(content))

    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(settings, "EMAIL_FROM", "InsightFlow <hello@example.com>")
    monkeypatch.setattr(delivery_service, "_post", post)
    return sent


def _bearer(access_token: str) -> dict[str, str]:
    return {"Authorization": f"Bearer {access_token}"}


async def _login(anon_client, email: str, password: str) -> int:
    return (await anon_client.post("/api/auth/login", json={"email": email, "password": password})).status_code


# ── Name ──────────────────────────────────────────────────────────────


async def test_change_name(client):
    res = await client.patch("/api/auth/me", json={"name": "  Ada King "})
    assert res.status_code == 200 and res.json()["name"] == "Ada King" and res.json()["has_password"]
    assert (await client.get("/api/auth/me")).json()["name"] == "Ada King"
    assert (await client.patch("/api/auth/me", json={"name": " "})).status_code == 422


# ── Changing the password ─────────────────────────────────────────────


async def test_change_password_ends_every_other_session(anon_client, test_user):
    here = (await anon_client.post("/api/auth/login", json={"email": test_user.email, "password": OLD})).json()
    there = (await anon_client.post("/api/auth/login", json={"email": test_user.email, "password": OLD})).json()
    res = await anon_client.put(
        "/api/auth/password", json={"current_password": OLD, "new_password": NEW}, headers=_bearer(here["access_token"])
    )
    assert res.status_code == 200, res.text
    for old in (here, there):
        assert (await anon_client.get("/api/auth/me", headers=_bearer(old["access_token"]))).status_code == 401
        renewed = await anon_client.post("/api/auth/refresh", json={"refresh_token": old["refresh_token"]})
        assert renewed.status_code == 401
    fresh = res.json()
    assert (await anon_client.get("/api/auth/me", headers=_bearer(fresh["access_token"]))).status_code == 200
    renewed = await anon_client.post("/api/auth/refresh", json={"refresh_token": fresh["refresh_token"]})
    assert renewed.status_code == 200
    assert await _login(anon_client, test_user.email, OLD) == 401
    assert await _login(anon_client, test_user.email, NEW) == 200


@pytest.mark.parametrize(("body", "status", "says"), [
    ({"new_password": NEW}, 400, "Enter your current password"),
    ({"new_password": NEW, "current_password": "wrong"}, 400, "not your current password"),
    ({"new_password": "x" * 73, "current_password": OLD}, 422, "too long"),
])
async def test_change_password_refusals(client, anon_client, test_user, body, status, says):
    res = await client.put("/api/auth/password", json=body)
    assert res.status_code == status and says in res.text
    assert await _login(anon_client, test_user.email, OLD) == 200


async def test_a_google_account_can_add_a_password_and_keep_both(anon_client, google):
    email = "grace@example.com"
    made = (await anon_client.post("/api/auth/google", json={"code": email})).json()
    res = await anon_client.put(
        "/api/auth/password", json={"new_password": NEW}, headers=_bearer(made["access_token"])
    )
    assert res.status_code == 200
    assert (await anon_client.post("/api/auth/google", json={"code": email})).status_code == 200
    assert await _login(anon_client, email, NEW) == 200  # Google did not take it away again


async def test_an_older_google_account_keeps_the_password_it_adds(anon_client, google, db):
    """Accounts from before addresses were marked as confirmed."""
    user = await create_user(db, name="G", email="old@example.com", password=None, provider="google")
    user.email_verified_at = None
    await db.commit()
    made = (await anon_client.post("/api/auth/google", json={"code": user.email})).json()
    user.email_verified_at = None
    await db.commit()
    headers = _bearer(made["access_token"])
    assert (await anon_client.get("/api/auth/me", headers=headers)).json()["email_verified"] is True
    await anon_client.put("/api/auth/password", json={"new_password": NEW}, headers=headers)
    await anon_client.post("/api/auth/google", json={"code": user.email})
    assert await _login(anon_client, user.email, NEW) == 200


# ── A fresh Google sign-in instead of a forgotten password ────────────


@pytest_asyncio.fixture
async def both(anon_client, google, db):
    """An account with a password and a confirmed address, just signed in with Google."""
    user = await create_user(db, name="Ada", email="both@example.com", password=OLD)
    user.email_verified_at = datetime.now(UTC)
    await db.commit()
    made = (await anon_client.post("/api/auth/google", json={"code": user.email})).json()

    async def change(access_token, **body):
        return await anon_client.put(
            "/api/auth/password", json={"new_password": NEW, **body}, headers=_bearer(access_token)
        )

    change.user, change.tokens = user, made
    return change


def _claims(access_token: str) -> dict:
    return jwt.decode(access_token, options={"verify_signature": False})


async def test_a_fresh_google_sign_in_replaces_a_forgotten_password(both, anon_client):
    res = await both(both.tokens["access_token"])
    assert res.status_code == 200
    assert await _login(anon_client, both.user.email, NEW) == 200
    old = await anon_client.get("/api/auth/me", headers=_bearer(both.tokens["access_token"]))
    assert old.status_code == 401
    # The new tokens do not carry the exception on.
    assert "via" not in _claims(res.json()["access_token"])
    assert (await both(res.json()["access_token"])).status_code == 400


async def test_a_wrong_current_password_still_fails_after_google(both):
    for wrong in ("wrong", ""):
        assert (await both(both.tokens["access_token"], current_password=wrong)).status_code == 400


async def test_the_exception_is_not_in_other_tokens(both, anon_client):
    login = (await anon_client.post("/api/auth/login", json={"email": both.user.email, "password": OLD})).json()
    renewed = (await anon_client.post(
        "/api/auth/refresh", json={"refresh_token": both.tokens["refresh_token"]})).json()
    for other in (login, renewed):
        assert "via" not in _claims(other["access_token"])
        assert (await both(other["access_token"])).status_code == 400
    assert "via" not in _claims(both.tokens["refresh_token"])


async def test_the_exception_lasts_ten_minutes(both):
    claims = _claims(both.tokens["access_token"])
    for age, status in ((11 * 60, 400), (9 * 60, 200)):
        aged = jwt.encode({**claims, "iat": int(time.time()) - age}, settings.JWT_SECRET_KEY, algorithm="HS256")
        assert (await both(aged)).status_code == status


async def test_deleting_still_needs_the_password_after_google(both, anon_client):
    res = await anon_client.request(
        "DELETE", "/api/auth/me", json={"confirm_email": both.user.email},
        headers=_bearer(both.tokens["access_token"]),
    )
    assert res.status_code == 400 and "Enter your password" in res.json()["detail"]


# ── Forgot and reset ──────────────────────────────────────────────────


async def _link(anon_client, outbox, email: str) -> str:
    assert (await anon_client.post("/api/auth/password/forgot", json={"email": email})).status_code == 200
    return outbox[-1]["text"].split("reset-password?token=")[1].split()[0]


async def test_forgot_answers_the_same_for_everyone(anon_client, outbox, test_user):
    known = await anon_client.post("/api/auth/password/forgot", json={"email": test_user.email})
    unknown = await anon_client.post("/api/auth/password/forgot", json={"email": "nobody@example.com"})
    assert known.json() == unknown.json() == {"email_reset": True}
    assert known.status_code == unknown.status_code == 200
    assert [m["to"] for m in outbox] == [[test_user.email]]
    assert f"{settings.FRONTEND_URL}/reset-password?token=" in outbox[0]["text"]


async def test_forgot_when_email_is_not_set_up(anon_client, outbox, test_user, monkeypatch):
    monkeypatch.setattr(settings, "RESEND_API_KEY", None)
    res = await anon_client.post("/api/auth/password/forgot", json={"email": test_user.email})
    assert res.json() == {"email_reset": False} and outbox == []


async def test_an_email_that_fails_is_logged_without_the_link(anon_client, outbox, test_user, monkeypatch, caplog):
    async def fails(*_, **__):
        raise delivery_service.DeliveryFailed("The email service could not be reached.")

    monkeypatch.setattr(delivery_service, "_post", fails)
    res = await anon_client.post("/api/auth/password/forgot", json={"email": test_user.email})
    assert res.status_code == 200
    assert "was not sent" in caplog.text and "token=" not in caplog.text and test_user.email not in caplog.text


async def test_a_reset_link_works_once_and_confirms_the_address(anon_client, client, outbox, test_user, db):
    db.add(ApiKey(user_id=test_user.id, name="k", key_hash="h", prefix="ifk_"))
    await db.commit()
    token = await _link(anon_client, outbox, test_user.email)
    body = {"token": token, "new_password": NEW}
    res = await anon_client.post("/api/auth/password/reset", json=body)
    assert res.status_code == 200, res.text
    me = (await anon_client.get("/api/auth/me", headers=_bearer(res.json()["access_token"]))).json()
    assert me["email_verified"] and me["has_password"]
    assert (await client.get("/api/auth/me")).status_code == 401  # signed in before the reset
    assert await _login(anon_client, test_user.email, NEW) == 200
    # Nobody had shown that they own this address, so a key made before may be a stranger's.
    assert await db.scalar(select(ApiKey.revoked_at)) is not None
    again = await anon_client.post("/api/auth/password/reset", json=body)
    assert again.status_code == 400 and "already used" in again.json()["detail"]


async def test_reset_links_that_do_not_work(anon_client, outbox, test_user, authed_client, monkeypatch):
    client, access = authed_client

    async def reset(token):
        res = await anon_client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW})
        return res.status_code

    assert await reset("nonsense") == 400
    assert await reset(access) == 400  # another kind of token
    link = await _link(anon_client, outbox, test_user.email)
    assert (await anon_client.get("/api/auth/me", headers=_bearer(link))).status_code == 401
    changed = await client.put("/api/auth/password", json={"current_password": OLD, "new_password": "another one 22"})
    assert changed.status_code == 200
    assert await reset(link) == 400  # the password has changed since
    monkeypatch.setattr(tokens, "RESET_LIFETIME", timedelta(seconds=-1))
    assert await reset(await _link(anon_client, outbox, test_user.email)) == 400


async def test_the_same_link_sent_twice_at_once(anon_client, outbox, test_user, test_engine, monkeypatch):
    from sqlalchemy.ext.asyncio import AsyncSession

    token, real = await _link(anon_client, outbox, test_user.email), account_service.hash_password

    async def slow(password):
        async with AsyncSession(test_engine) as other:  # the first request finishes meanwhile
            user = await other.get(User, test_user.id)
            user.token_version = 1
            await other.commit()
        return await real(password)

    monkeypatch.setattr(account_service, "hash_password", slow)
    res = await anon_client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW})
    assert res.status_code == 400


async def test_a_google_account_can_reset_its_way_to_a_password(anon_client, google, outbox):
    await anon_client.post("/api/auth/google", json={"code": "grace@example.com"})
    token = await _link(anon_client, outbox, "grace@example.com")
    res = await anon_client.post("/api/auth/password/reset", json={"token": token, "new_password": NEW})
    assert res.status_code == 200
    assert (await anon_client.post("/api/auth/google", json={"code": "grace@example.com"})).status_code == 200
    assert await _login(anon_client, "grace@example.com", NEW) == 200


async def test_a_refused_new_password_does_not_use_up_the_link(anon_client, outbox, test_user):
    token = await _link(anon_client, outbox, test_user.email)
    for password, status in (("short", 422), (NEW, 200)):
        res = await anon_client.post("/api/auth/password/reset", json={"token": token, "new_password": password})
        assert res.status_code == status


# ── Deleting an account ───────────────────────────────────────────────


async def _fill(db, workspace: Workspace, user: User, label: str) -> None:
    """One row in every table, all by this person."""
    now, w, u = datetime.now(UTC), {"workspace_id": workspace.id}, {"user_id": user.id}

    async def add(row):
        db.add(row)
        await db.flush()
        return row

    ds = await add(Dataset(**w, **u, name=label, source_type="csv", file_path=f"{label}/raw", clean_path=f"{label}/clean"))
    d = {"dataset_id": ds.id}
    await add(Metric(**d, kind="measure", name="revenue", expression="SUM(x)"))
    insight = await add(Insight(**w, **d, kind="spike", severity="info", narrative="n", acknowledged_by=user.id))
    await add(Query(**d, **u, type="sql", verified_by=user.id, verified_at=now))
    found = await add(Investigation(**w, **d, **u, insight_id=insight.id, title="t"))
    await add(ShareLink(investigation_id=found.id, created_by=user.id, slug=label))
    await add(DocumentCheck(**w, **d, **u, title="t", body="b"))
    await add(Goal(**w, **d, **u, metric="revenue", grain="month", target=1.0))
    await add(DatasetSnapshot(**d, loaded_at=now, row_count=1))
    board = await add(Dashboard(**w, **u, name=label))
    await add(Report(**w, **d, **u, dashboard_id=board.id, name=label, pdf_path=f"{label}/pdf"))
    await add(DeliveryChannel(**w, created_by=user.id, kind="slack", label="l", config="c", cadence="daily"))
    await add(ApiKey(**w, **u, name="k", key_hash=label, prefix="ifk_"))
    await add(WorkspaceInvite(**w, invited_by=user.id, email="x@example.com", role="viewer", token_hash=label, expires_at=now))
    await add(AuditEvent(**w, **u, actor=user.email, action="query.asked", created_at=now))
    await db.commit()


@pytest.fixture
def deleted_files(monkeypatch):
    gone = []

    async def delete(key):
        if key.endswith("clean"):
            raise OSError("storage is away")
        gone.append(key)

    monkeypatch.setattr(storage_service, "delete_object", delete)
    return gone


def _delete(client, email, password=OLD):
    return client.request("DELETE", "/api/auth/me", json={"confirm_email": email, "password": password})


async def test_delete_account(client, db, test_user, deleted_files, caplog):
    own = await db.scalar(select(Workspace).where(Workspace.owner_id == test_user.id))
    boss = await create_user(db, name="Boss", email="boss@example.com", password=OLD)
    theirs = await db.scalar(select(Workspace).where(Workspace.owner_id == boss.id))
    db.add(WorkspaceMember(workspace_id=theirs.id, user_id=test_user.id, role="editor"))
    await _fill(db, own, test_user, "mine")
    await _fill(db, theirs, test_user, "theirs")
    before = await db.scalar(select(Dataset.updated_at).where(Dataset.name == "theirs"))
    gone, boss_id, own_id, their_id = test_user.id, boss.id, own.id, theirs.id

    res = await _delete(client, f" {test_user.email.upper()} ")
    assert res.status_code == 200 and res.json() == {"status": "deleted"}, res.text

    db.expire_all()
    for table in Base.metadata.sorted_tables:
        rows = (await db.execute(select(table))).mappings().all()
        for column in table.columns:
            for row in rows:
                assert row[column.name] not in (gone, own_id), f"{table.name}.{column.name}"
        if table.name not in ("users", "workspaces", "workspace_members", "api_keys", "audit_events"):
            assert len(rows) == 1, table.name  # the one in the other workspace is still there
    for column in account_service.HANDED_OVER:
        assert (await db.execute(select(column))).scalars().all() == [boss_id], str(column)
    assert await db.scalar(select(Dataset.updated_at)) == before
    left = await db.scalar(select(AuditEvent).where(AuditEvent.action == "team.left"))
    assert left.workspace_id == their_id and left.actor.startswith("test-")

    assert sorted(deleted_files) == ["mine/pdf", "mine/raw"]
    assert "mine/clean" in caplog.text  # could not be removed, so it is written down
    assert (await client.get("/api/auth/me")).status_code == 401


async def test_every_reference_to_a_person_is_dealt_with():
    """A column added later fails here instead of failing a real deletion."""
    handled = {c.property.columns[0] for c in (
        *account_service.HANDED_OVER, *account_service.FORGOTTEN, *account_service.REMOVED, Workspace.owner_id)}
    refers = {fk.parent for t in Base.metadata.sorted_tables for fk in t.foreign_keys if fk.column.table.name == "users"}
    assert refers == handled
    assert all(c.property.columns[0].nullable for c in account_service.FORGOTTEN)
    outside = {t.name for t in Base.metadata.sorted_tables if account_service._inside(t, []) is None}
    assert outside == {"users", "workspaces"}


@pytest.mark.parametrize(("email", "password", "says"), [
    ("someone@example.com", OLD, "to confirm"), (None, None, "Enter your password"), (None, "wrong", "not your password"),
])
async def test_delete_needs_the_email_and_the_password(client, test_user, email, password, says):
    res = await _delete(client, email or test_user.email, password)
    assert res.status_code == 400 and says in res.json()["detail"]
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_a_google_account_is_deleted_without_a_password(anon_client, google, db):
    made = (await anon_client.post("/api/auth/google", json={"code": "grace@example.com"})).json()
    res = await anon_client.request(
        "DELETE", "/api/auth/me", json={"confirm_email": "grace@example.com"}, headers=_bearer(made["access_token"])
    )
    assert res.status_code == 200
    assert await db.scalar(select(User).where(User.email == "grace@example.com")) is None


async def test_delete_waits_while_other_people_are_in_the_workspace(client, db, test_user):
    own = await db.scalar(select(Workspace).where(Workspace.owner_id == test_user.id))
    sam = await create_user(db, name="Sam", email=f"{uuid.uuid4().hex}@example.com", password=None)
    db.add(WorkspaceMember(workspace_id=own.id, user_id=sam.id, role="viewer"))
    await db.commit()
    res = await _delete(client, test_user.email)
    assert res.status_code == 409 and own.name in res.json()["detail"]
    assert (await client.get("/api/auth/me")).status_code == 200


async def test_account_events_are_in_the_activity_log(anon_client, client, test_user, db):
    res = await client.put("/api/auth/password", json={"current_password": OLD, "new_password": NEW})
    log = (await anon_client.get("/api/audit", headers=_bearer(res.json()["access_token"]))).json()["events"]
    assert log[0]["label"] == "Changed their password"


# ── Someone else registered your address ──────────────────────────────


@pytest_asyncio.fixture
async def stranger(db, test_engine):
    """They made an account with an address that is not theirs, and have a request under way."""
    made = await create_user(db, name="S", email="victim@example.com", password=OLD)
    async with async_sessionmaker(test_engine, expire_on_commit=False, autoflush=False)() as theirs:
        user = await theirs.get(User, made.id)
        await theirs.commit()
        yield theirs, user


OWNER = GooglePerson(email="victim@example.com", name="Victim")


async def test_a_password_change_under_way_does_not_survive_the_owner(db, stranger, anon_client):
    theirs, user = stranger
    owner, removed = await account_service.sign_in_with_google(db, OWNER)
    assert removed and owner.password is None
    with pytest.raises(account_service.AccountChanged):
        await account_service.set_password(theirs, user, NEW)
    await db.refresh(owner)
    assert owner.password is None and await _login(anon_client, owner.email, NEW) == 401


async def test_a_password_change_just_before_the_owner_leaves_no_session(db, stranger, monkeypatch):
    """The owner's request has read the account already when the stranger's change is saved."""
    theirs, user = stranger
    real = auth_service.confirm_address

    async def late(session, account):
        await session.commit()
        await account_service.set_password(theirs, user, NEW)
        return await real(session, account)

    monkeypatch.setattr(auth_service, "confirm_address", late)
    owner, removed = await account_service.sign_in_with_google(db, OWNER)
    assert removed and owner.password is None
    assert owner.token_version != user.token_version  # or the stranger's new tokens would still open it


async def test_the_owner_ends_everything_a_stranger_could_come_back_through(db, stranger, google, anon_client):
    _, user = stranger
    workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    home = workspace.id
    second = await create_user(db, name="Second", email="second@example.com", password=OLD)
    dataset = Dataset(workspace_id=workspace.id, user_id=user.id, name="Kept", source_type="csv")
    db.add(dataset)
    await db.flush()
    finding = Investigation(workspace_id=workspace.id, dataset_id=dataset.id, user_id=user.id, title="t", status="done", params={})
    db.add(finding)
    await db.flush()
    db.add_all([
        WorkspaceMember(workspace_id=workspace.id, user_id=second.id, role="admin"),
        WorkspaceInvite(workspace_id=workspace.id, email="third@example.com", role="admin", token_hash="a" * 64,
                        expires_at=datetime.now(UTC) + timedelta(days=7)),
        DeliveryChannel(workspace_id=workspace.id, created_by=user.id, kind="webhook", label="x",
                        config=encrypt('{"url": "https://x.example"}'), cadence="daily", active=True),
        ShareLink(investigation_id=finding.id, created_by=user.id, slug="open", include_receipts=True, views=0),
        Dashboard(workspace_id=workspace.id, user_id=user.id, name="D", layout_json=[], is_public=True, public_slug="board"),
    ])
    await db.commit()

    made = (await anon_client.post("/api/auth/google", json={"code": user.email})).json()

    db.expire_all()
    assert (await db.scalars(select(WorkspaceMember.user_id).where(WorkspaceMember.workspace_id == home))).all() == [user.id]
    assert await db.scalar(select(WorkspaceInvite.id)) is None
    assert await db.scalar(select(DeliveryChannel.active)) is False
    for page in ("/s/open", "/d/board"):
        assert (await anon_client.get(page)).status_code == 404
    assert await db.scalar(select(Dataset.name)) == "Kept"
    for word in ("no longer works", "other people", "invites", "deliveries", "public links", "Team page"):
        assert word in made["notice"]
    assert "API keys" not in made["notice"]  # there were none
    # The owner can see in the log who was removed, in case it was a colleague.
    removed = await db.scalar(select(AuditEvent).where(AuditEvent.action == "team.removed"))
    assert removed.target == "second@example.com"


async def test_a_confirmed_account_keeps_its_team(db, stranger, google, anon_client):
    _, user = stranger
    account = await db.get(User, user.id)
    account.email_verified_at = datetime.now(UTC)
    workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    second = await create_user(db, name="Second", email="second@example.com", password=OLD)
    db.add(WorkspaceMember(workspace_id=workspace.id, user_id=second.id, role="admin"))
    await db.commit()
    assert (await anon_client.post("/api/auth/google", json={"code": user.email})).json()["notice"] is None
    assert len((await db.scalars(select(WorkspaceMember).where(WorkspaceMember.workspace_id == workspace.id))).all()) == 2


async def test_a_key_under_way_does_not_survive_the_owner(db, stranger):
    """A key, an invite and a delivery outlive the session that made them, so it is looked at again."""
    from fastapi import HTTPException

    from app.dependencies import Access, look_again

    theirs, user = stranger
    workspace = await theirs.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    access = Access(user, workspace, "owner")
    await look_again(theirs, access)
    await theirs.commit()
    await account_service.sign_in_with_google(db, OWNER)
    with pytest.raises(HTTPException) as refused:
        await look_again(theirs, access)
    assert refused.value.status_code == 401


async def test_a_first_password_needs_a_fresh_google_sign_in(anon_client, google):
    """Otherwise a token someone copied is enough to keep the account."""
    made = (await anon_client.post("/api/auth/google", json={"code": "grace@example.com"})).json()
    renewed = (await anon_client.post("/api/auth/refresh", json={"refresh_token": made["refresh_token"]})).json()
    res = await anon_client.put(
        "/api/auth/password", json={"new_password": NEW}, headers=_bearer(renewed["access_token"])
    )
    assert res.status_code == 400 and "Google" in res.json()["detail"]


# ── API keys ──────────────────────────────────────────────────────────


@pytest.mark.parametrize("how", ["change", "reset"])
async def test_a_new_password_ends_every_key(anon_client, db, test_user, how):
    """Someone who knew the old one may have made a key, and it opens the same data."""
    test_user.email_verified_at = datetime.now(UTC)  # so this is not about who owns the address
    other = await create_user(db, name="Other", email="other@example.com", password=OLD)
    db.add(ApiKey(user_id=other.id, name="theirs", key_hash="t", prefix="ifk_"))
    await db.commit()
    mine = _bearer(tokens.create_access_token(test_user.id, test_user.token_version))
    keys = [(await anon_client.post("/api/api-keys", json={"name": n}, headers=mine)).json()["plaintext"] for n in "ab"]
    ping = {"jsonrpc": "2.0", "id": 1, "method": "ping"}

    async def opens(key):
        return (await anon_client.post("/api/mcp", json=ping, headers=_bearer(key))).status_code

    assert [await opens(k) for k in keys] == [200, 200]
    if how == "change":
        res = await anon_client.put(
            "/api/auth/password", json={"current_password": "testpassword123", "new_password": NEW}, headers=mine
        )
        assert res.status_code == 200, res.text
    else:
        await db.refresh(test_user)
        token = tokens.create_reset_token(test_user.id, account_service._state(test_user))
        _, ended = await account_service.reset_password(db, token, NEW)
        assert ended == ["API keys"]
    assert [await opens(k) for k in keys] == [401, 401]
    said = await db.scalar(select(AuditEvent.target).where(AuditEvent.action.in_(("auth.password_changed", "auth.password_reset"))))
    assert said == "2 API keys ended too"
    assert await db.scalar(select(ApiKey.revoked_at).where(ApiKey.name == "theirs")) is None


async def test_a_person_has_at_most_ten_keys(client, db, test_user):
    async def make():
        return await client.post("/api/api-keys", json={"name": "k"})

    made = [await make() for _ in range(10)]
    assert {r.status_code for r in made} == {201}
    refused = await make()
    assert refused.status_code == 409
    assert refused.json()["detail"] == "You have 10 keys, and 10 is the most. Revoke one you no longer use first."
    assert (await client.delete(f"/api/api-keys/{made[0].json()['id']}")).status_code == 200
    assert (await make()).status_code == 201
