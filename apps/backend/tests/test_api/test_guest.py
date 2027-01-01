"""The demo: what a guest gets, what is refused, how it becomes an account, and how it ends."""
from __future__ import annotations

import io
import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import func, select, update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import Base, Dataset, Insight, User, Workspace
from app.services import account_service, auth_service, guest_service, storage_service
from app.services.ai import budget
from app.workers import eda_worker

NEW = {"name": "Robin Hale", "email": "robin@example.com", "password": "a-long-password"}


@pytest_asyncio.fixture(autouse=True)
async def sessions(test_engine, monkeypatch):
    """Background work opens its own session. Point it at the test database."""
    guest_service.reset()
    maker = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    monkeypatch.setattr(eda_worker, "AsyncSessionLocal", maker)
    return maker


@pytest.fixture
def no_load(monkeypatch):
    """Most of these tests are about the account, and loading the shop takes seconds."""
    loaded = []

    async def fake(dataset_id):
        loaded.append(dataset_id)
        eda_worker.release(dataset_id)

    monkeypatch.setattr(guest_service, "load_shop", fake)
    return loaded


async def _open(client) -> dict:
    res = await client.post("/api/auth/guest")
    assert res.status_code == 201, res.text
    return res.json()


def _as(tokens: dict) -> dict[str, str]:
    return {"Authorization": f"Bearer {tokens['access_token']}"}


async def _guest(db, *, hours_old: float = 0) -> User:
    user = await auth_service.create_user(
        db, name="Guest", email=f"guest-{uuid.uuid4().hex}@{guest_service.DOMAIN}", password=None, provider="guest"
    )
    await db.execute(update(User).where(User.id == user.id).values(
        created_at=datetime.now(UTC) - timedelta(hours=hours_old)
    ))
    await db.commit()
    await db.refresh(user)
    return user


# ── Opening it ────────────────────────────────────────────────────────


async def test_one_request_opens_a_demo_with_a_finding_in_it(anon_client, fake_ai, db):
    headers = _as(await _open(anon_client))
    me = (await anon_client.get("/api/auth/me", headers=headers)).json()
    assert me["provider"] == "guest" and me["email"].endswith(".invalid")
    assert (me["has_password"], me["email_verified"]) == (False, False)
    left = datetime.fromisoformat(me["ends_at"]) - datetime.now(UTC)
    assert timedelta(hours=23) < left <= timedelta(hours=24)

    sets = (await anon_client.get("/api/sources", headers=headers)).json()
    assert [(d["eda_status"], d["is_sample"]) for d in sets] == [("done", True)]
    brief = (await anon_client.get("/api/brief", headers=headers)).json()
    assert brief["lead"] and brief["pulse"] and not brief["processing"]
    detail = (await anon_client.get(f"/api/sources/{sets[0]['id']}", headers=headers)).json()
    assert detail["ai_summary"] and detail["metrics"] and detail["kpis"]
    # A model was there and was not asked, so the whole allowance is left and nobody waited for it.
    assert fake_ai.requests == [] and sum(budget._memory.values()) == 0
    spaces = (await anon_client.get("/api/workspaces", headers=headers)).json()
    assert [(w["name"], w["role"]) for w in spaces] == [("Demo", "owner")]


async def test_it_opens_even_when_the_shop_cannot_be_stored(anon_client, monkeypatch):
    async def down(*_, **__):
        raise OSError("storage is away")

    monkeypatch.setattr(storage_service, "upload_bytes", down)
    headers = _as(await _open(anon_client))
    assert (await anon_client.get("/api/sources", headers=headers)).json() == []


async def test_opening_is_limited_by_address(anon_client, no_load):
    for _ in range(5):
        await _open(anon_client)
    refused = await anon_client.post("/api/auth/guest")
    assert refused.status_code == 429 and "Wait" in refused.json()["detail"]
    assert len(no_load) == 5


async def test_demos_in_use_are_never_removed_for_another(anon_client, db, no_load, monkeypatch):
    monkeypatch.setattr(settings, "MAX_GUESTS", 2)
    first, second = await _open(anon_client), await _open(anon_client)
    full = await anon_client.post("/api/auth/guest")
    assert full.status_code == 429 and full.json()["detail"] == guest_service.FULL

    # Two hours later. The second is still in use, so the first makes room.
    await db.execute(update(User).values(created_at=datetime.now(UTC) - timedelta(hours=2)))
    await db.commit()
    guest_service.reset()
    assert (await anon_client.get("/api/auth/me", headers=_as(second))).status_code == 200
    await _open(anon_client)
    assert (await anon_client.get("/api/auth/me", headers=_as(first))).status_code == 401
    assert (await anon_client.get("/api/auth/me", headers=_as(second))).status_code == 200
    assert await db.scalar(select(func.count(User.id))) == 2


# ── It is not an account ──────────────────────────────────────────────


async def test_a_guest_never_counts_as_confirmed(db):
    user = await _guest(db)
    assert user.email_verified_at is None and not auth_service.address_confirmed(user)
    assert not await auth_service.confirm_address(db, user)
    assert not await auth_service.change_password(db, user, "a-long-password")
    assert await auth_service.authenticate_user(db, user.email, "") is None
    assert user.password is None and user.email_verified_at is None


async def test_no_reset_link_and_no_google_for_a_guest(anon_client, db, monkeypatch):
    from app.services import google_auth

    user, sent = await _guest(db), []

    async def send(**mail):
        sent.append(mail)

    monkeypatch.setattr(account_service, "send_reset", send)
    monkeypatch.setattr(settings, "RESEND_API_KEY", "key")
    monkeypatch.setattr(settings, "EMAIL_FROM", "a@example.com")
    await anon_client.post("/api/auth/password/forgot", json={"email": user.email})
    assert sent == []

    async def who_is(**_):
        return google_auth.GooglePerson(email=user.email, name="Mallory")

    monkeypatch.setattr(google_auth, "who_is", who_is)
    assert (await anon_client.post("/api/auth/google", json={"code": "x"})).status_code == 401
    await db.refresh(user)
    assert user.provider == "guest" and user.email_verified_at is None


@pytest.mark.parametrize(("method", "path"), list(guest_service.REFUSED))
async def test_what_reaches_others_needs_an_account(anon_client, no_load, method, path):
    headers = _as(await _open(anon_client))
    for part in ("token", "channel_id", "dashboard_id", "investigation_id"):
        path = path.replace(f"{{{part}}}", str(uuid.uuid4()))
    res = await anon_client.request(method, path, headers=headers, json={})
    assert res.status_code == 403
    assert res.json()["detail"].startswith("Create an account to ")


async def test_an_account_is_not_stopped_by_that_list(client):
    made = (await client.post("/api/dashboards", json={"name": "Week"})).json()["id"]
    assert (await client.post(f"/api/dashboards/{made}/share", json={})).status_code == 200
    assert (await client.post("/api/api-keys", json={"name": "Laptop"})).status_code == 201


async def test_a_guest_works_with_the_data(anon_client, monkeypatch):
    headers = _as(await _open(anon_client))
    shop = (await anon_client.get("/api/sources", headers=headers)).json()[0]["id"]

    async def post(path, **kwargs):
        return await anon_client.post(path, headers=headers, **kwargs)

    sql = await post("/api/queries/sql", json={"dataset_id": shop, "sql": "SELECT COUNT(*) AS n FROM data"})
    assert sql.status_code == 200, sql.text
    found = (await anon_client.get("/api/brief", headers=headers)).json()["lead"]
    started = await post("/api/investigations", json={"dataset_id": shop, "insight_id": found["id"]})
    assert started.status_code == 202, started.text
    assert (await post("/api/dashboards", json={"name": "Week"})).status_code == 201
    assert (await post("/api/documents", json={"dataset_id": shop, "text": "Revenue fell 5% last week."})).status_code == 202

    small = {"file": ("a.csv", io.BytesIO(b"day,sales\n2026-01-01,5\n2026-01-02,7\n"), "text/csv")}
    assert (await post("/api/sources/upload", files=small)).status_code == 201
    large = {"file": ("b.csv", io.BytesIO(b"x" * (settings.GUEST_UPLOAD_MB * 1024 * 1024 + 1)), "text/csv")}
    refused = await post("/api/sources/upload", files=large)
    assert refused.status_code == 403 and "Create an account to upload up to 10 MB." in refused.json()["detail"]


# ── The allowance ─────────────────────────────────────────────────────


async def test_an_unconfirmed_address_gets_fewer_ai_calls(db, test_user):
    async def own(user):
        return await db.scalar(select(Workspace.id).where(Workspace.owner_id == user.id))

    google = await auth_service.create_user(db, name="Ada", email="ada@example.com", password=None, provider="google")
    guest = await _guest(db)
    assert await budget.ceiling(db, await own(google)) == settings.WORKSPACE_DAILY_AI_CEILING == 200
    for user in (guest, test_user):
        assert await budget.ceiling(db, await own(user)) == 20
        budget.charge_to(await own(user))
        for _ in range(20):
            await budget.spend()
        with pytest.raises(budget.UsedUp, match="its 20 AI calls .* not confirmed, gets 20 a day"):
            await budget.spend()
        assert not await budget.has_budget(db, await own(user))


async def test_they_can_never_use_up_everyones_day(db, monkeypatch):
    monkeypatch.setattr(settings, "APP_DAILY_AI_CEILING", 10)
    google = await auth_service.create_user(db, name="Ada", email="ada@example.com", password=None, provider="google")
    spent = 0
    for _ in range(3):
        user = await _guest(db)
        budget.charge_to(await db.scalar(select(Workspace.id).where(Workspace.owner_id == user.id)))
        for _ in range(4):
            try:
                await budget.spend()
                spent += 1
            except budget.UsedUp as exc:
                assert str(exc) == budget.SHARE_USED_UP
    assert spent == 6 == budget._memory[budget._key("app")]
    budget.charge_to(await db.scalar(select(Workspace.id).where(Workspace.owner_id == google.id)))
    for _ in range(4):
        await budget.spend()


# ── Keeping it ────────────────────────────────────────────────────────


async def test_a_demo_becomes_an_account_with_everything_in_it(anon_client, db, no_load):
    old = await _open(anon_client)
    before = (await anon_client.get("/api/sources", headers=_as(old))).json()
    res = await anon_client.post("/api/auth/keep", headers=_as(old), json={**NEW, "email": "Robin@Example.com"})
    assert res.status_code == 200, res.text

    me = (await anon_client.get("/api/auth/me", headers=_as(res.json()))).json()
    assert (me["name"], me["email"], me["provider"]) == ("Robin Hale", "robin@example.com", "email")
    assert me["has_password"] and not me["email_verified"] and me["ends_at"] is None
    after = (await anon_client.get("/api/sources", headers=_as(res.json()))).json()
    assert [d["id"] for d in after] == [d["id"] for d in before] and after
    assert (await anon_client.get("/api/workspaces", headers=_as(res.json()))).json()[0]["name"] == "Robin Hale's Workspace"

    # The old sessions are over, and the new password works.
    assert (await anon_client.get("/api/auth/me", headers=_as(old))).status_code == 401
    assert (await anon_client.post("/api/auth/refresh", json={"refresh_token": old["refresh_token"]})).status_code == 401
    signed_in = await anon_client.post("/api/auth/login", json={k: NEW[k] for k in ("email", "password")})
    assert signed_in.status_code == 200
    # It may do what a demo may not.
    assert (await anon_client.post("/api/api-keys", headers=_as(res.json()), json={"name": "Laptop"})).status_code == 201

    # And no round of deleting takes it, however old it is.
    await db.execute(update(User).values(created_at=datetime.now(UTC) - timedelta(days=9)))
    await db.commit()
    user_id = uuid.UUID(me["id"])
    assert await guest_service.remove_ended([user_id]) == 0 and await db.scalar(select(User.id)) == user_id


async def test_keeping_is_refused_when_it_cannot_work(anon_client, client, test_user, db, no_load):
    guest, used = _as(await _open(anon_client)), test_user.email
    taken = await anon_client.post("/api/auth/keep", headers=guest, json={**NEW, "email": used})
    assert taken.status_code == 409 and "already an account" in taken.json()["detail"]
    assert (await anon_client.post("/api/auth/keep", headers=guest, json={**NEW, "password": "short"})).status_code == 422
    assert (await anon_client.post("/api/auth/keep", json=NEW)).status_code == 401
    assert (await client.post("/api/auth/keep", json=NEW)).status_code == 409  # an account already
    assert (await anon_client.get("/api/auth/me", headers=guest)).json()["provider"] == "guest"

    # Deleted while the form was open, and the same address taken at the same moment.
    gone = await _guest(db)
    await guest_service.remove_ended([gone.id])
    with pytest.raises(guest_service.DemoOver):
        await guest_service.keep(db, gone, name="A", email="a@example.com", password="a-long-password")
    late = await _guest(db)
    with pytest.raises(auth_service.EmailTaken):
        await guest_service.keep(db, late, name="A", email=used, password="a-long-password")


# ── The end ───────────────────────────────────────────────────────────


async def test_after_a_day_it_is_closed_and_then_deleted(anon_client, client, test_user, db, no_load):
    tokens = await _open(anon_client)
    shop = (await db.scalars(select(Dataset))).one()
    file = storage_service.local_path(shop.file_path)
    db.add(Insight(
        dataset_id=shop.id, workspace_id=shop.workspace_id, kind="anomaly", severity="info", narrative="x",
    ))
    await db.execute(update(User).values(created_at=datetime.now(UTC) - timedelta(hours=25)))
    await db.commit()
    assert file.is_file()

    over = await anon_client.get("/api/auth/me", headers=_as(tokens))
    assert over.status_code == 401 and over.json()["detail"] == guest_service.ENDED
    assert (await anon_client.post("/api/auth/refresh", json={"refresh_token": tokens["refresh_token"]})).status_code == 401

    assert await guest_service.remove_ended() == 1
    assert list(await db.scalars(select(User.id))) == [test_user.id]  # just as old, and not a guest
    left = {t.name for t in Base.metadata.sorted_tables if await db.scalar(select(func.count()).select_from(t))}
    assert left == {"users", "workspaces", "workspace_members"}
    assert not file.exists()


async def test_one_round_deletes_the_oldest_and_not_too_many(db, monkeypatch):
    monkeypatch.setattr(guest_service, "_REMOVED_AT_ONCE", 2)
    made = [(await _guest(db, hours_old=h)).id for h in (30, 50, 40, 1)]
    assert await guest_service.remove_ended() == 2
    assert set(await db.scalars(select(User.id))) == {made[0], made[3]}


async def test_one_that_cannot_be_deleted_does_not_keep_the_others(db, monkeypatch):
    stuck, other = await _guest(db, hours_old=50), await _guest(db, hours_old=40)
    really = account_service.delete_account

    async def delete(session, user):
        if user.id == stuck.id:
            raise account_service.StillShared("no")
        return await really(session, user)

    monkeypatch.setattr(account_service, "delete_account", delete)
    assert await guest_service.remove_ended() == 1
    assert set(await db.scalars(select(User.id))) == {stuck.id} != {other.id}


async def test_opening_one_clears_the_old_ones(anon_client, db, no_load):
    old = await _guest(db, hours_old=30)
    await _open(anon_client)
    assert old.id not in set(await db.scalars(select(User.id)))


async def test_a_new_password_says_that_the_keys_ended(anon_client, no_load):
    demo = await _open(anon_client)
    account = (await anon_client.post("/api/auth/keep", headers=_as(demo), json=NEW)).json()
    change = {"current_password": NEW["password"], "new_password": "another-long-password"}
    await anon_client.post("/api/api-keys", headers=_as(account), json={"name": "Laptop"})
    first = (await anon_client.put("/api/auth/password", headers=_as(account), json=change)).json()
    assert first["notice"] == account_service.KEYS_ENDED
    back = {"current_password": change["new_password"], "new_password": NEW["password"]}
    assert (await anon_client.put("/api/auth/password", headers=_as(first), json=back)).json()["notice"] is None
