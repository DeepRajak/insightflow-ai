"""Document checks, through the API."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import DocumentCheck
from app.services.documents import service

TOTAL = 'SELECT SUM("revenue") FROM data'


def scripted(sql=TOTAL):
    return {"figures": [{"id": "F1", "reason": "", "readings": [
        {"meaning": "Total revenue", "compare": "none", "sql": sql, "earlier_sql": ""}]}]}


async def test_text_is_checked_and_kept(client, shop, db, fake_ai, monkeypatch):
    started = []

    async def later(check_id):
        started.append(check_id)

    monkeypatch.setattr(service, "run_impl", later)
    res = await client.post("/api/documents", json={"dataset_id": str(shop.id), "text": "Update\nRevenue was 5,000."})
    assert res.status_code == 202 and started == [res.json()["id"]]
    assert res.json()["title"] == "Update"

    fake_ai.replies.append(scripted())
    row = await db.get(DocumentCheck, uuid.UUID(started[0]))
    await service.run(db, row)
    body = (await client.get(f"/api/documents/{row.id}")).json()
    assert body["status"] == "done" and body["dataset_name"] == "Shop orders"
    assert body["result"]["figures"][0]["status"] == "mismatch"
    assert body["result"]["figures"][0]["readings"][0]["sql"] == TOTAL
    listed = (await client.get("/api/documents")).json()[0]
    assert listed["counts"]["mismatch"] == 1 and listed["started_by"] == body["started_by"] == "Test User"
    events = (await client.get("/api/audit?area=document")).json()
    assert "document.checked" in str(events)
    assert (await client.delete(f"/api/documents/{row.id}")).status_code == 200
    assert (await client.get(f"/api/documents/{row.id}")).status_code == 404


async def test_a_file_is_read_and_bad_ones_refused(client, shop, monkeypatch):
    async def later(check_id):
        pass

    monkeypatch.setattr(service, "run_impl", later)

    async def send(name, body):
        return await client.post(
            "/api/documents/file", files={"file": (name, body)}, data={"dataset_id": str(shop.id)}
        )

    ok = await send("board.txt", b"Revenue was 5,000.")
    assert ok.status_code == 202 and ok.json()["title"] == "board.txt"
    assert (await client.get(f"/api/documents/{ok.json()['id']}")).json()["text"] == "Revenue was 5,000."
    for name, body in (("a.exe", b"5,000"), ("a.txt", b"No figures here."), ("a.txt", b"5,000 " * 5000)):
        res = await send(name, body)
        assert res.status_code == 422 and res.json()["detail"]


async def test_a_file_is_not_read_for_someone_elses_dataset(client, shop, db, monkeypatch):
    from app.services.auth_service import create_user, get_user_default_workspace
    from app.services.documents import reader

    async def read(*args):
        raise AssertionError("it was read")

    monkeypatch.setattr(reader, "read_in_turn", read)
    other = await create_user(db, name="B", email="b@example.com", password="testpassword123")
    shop.workspace_id = (await get_user_default_workspace(db, other.id)).id
    await db.commit()
    for dataset_id in (shop.id, uuid.uuid4()):
        res = await client.post(
            "/api/documents/file", files={"file": ("a.txt", b"Revenue was 5,000.")}, data={"dataset_id": str(dataset_id)}
        )
        assert res.status_code == 404


async def test_a_second_click_and_a_pile_of_checks(client, shop, monkeypatch):
    started = []

    async def later(check_id):
        started.append(check_id)

    monkeypatch.setattr(service, "run_impl", later)

    async def send(text):
        return await client.post("/api/documents", json={"dataset_id": str(shop.id), "text": text})

    first, again = await send("Revenue was 5,000."), await send("Revenue was 5,000.")
    assert again.status_code == 202 and again.json()["id"] == first.json()["id"] and len(started) == 1
    for n in range(1, service.MAX_OPEN):
        assert (await send(f"Revenue was 5,00{n}.")).status_code == 202
    full = await send("Revenue was 6,000.")
    assert full.status_code == 409 and "already being checked" in full.json()["detail"]


async def test_an_interrupted_check_is_shown_as_stopped(client, shop, db):
    row = DocumentCheck(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t", body="b",
                        result={}, status="running", created_at=datetime.now(UTC) - timedelta(hours=1))
    db.add(row)
    await db.commit()
    assert (await client.get("/api/documents")).json()[0]["status"] == "failed"
    one = (await client.get(f"/api/documents/{row.id}")).json()
    assert one["status"] == "failed" and "Run it again" in one["error"]


async def test_failures_say_what_to_do_and_a_deleted_check_stops(shop, db, fake_ai, test_engine, monkeypatch):
    from app.database import session
    from app.services import query_service

    monkeypatch.setattr(session, "AsyncSessionLocal", async_sessionmaker(bind=test_engine, expire_on_commit=False))

    async def add(status="running"):
        row = DocumentCheck(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
                            body="Revenue was 5,000.", result={}, status=status)
        db.add(row)
        await db.commit()
        return row

    row = await add()
    await service.run_impl(str(row.id))  # no scripted reply, so no model answers
    await db.refresh(row)
    assert row.status == "failed" and "Try again in a minute" in row.error

    async def gone(*args, **kwargs):
        raise query_service.DataUnavailable("The rows of this dataset could not be loaded. Try again in a minute.")

    row = await add()
    with monkeypatch.context() as m:
        m.setattr(query_service, "run_untrusted_sql", gone)
        fake_ai.replies = [scripted()]
        await service.run_impl(str(row.id))
    await db.refresh(row)
    assert row.status == "failed" and row.error.startswith("The rows of this dataset")

    row = await add()
    key = row.id

    async def deleted_meanwhile(*args, **kwargs):
        async with session.AsyncSessionLocal() as other:
            await other.delete(await other.get(DocumentCheck, key))
            await other.commit()
        return "TABLE data"

    monkeypatch.setattr(service, "dataset_context", deleted_meanwhile)
    asked = len(fake_ai.requests)
    await service.run_impl(str(key))  # neither raises nor goes on asking the model
    assert len(fake_ai.requests) == asked and not service.LANE.jobs


async def test_another_workspace_cannot_read_it(client, shop, db, load):
    from app.services.auth_service import create_user, get_user_default_workspace

    other = await create_user(db, name="B", email="b@example.com", password="testpassword123", provider="email")
    theirs = await get_user_default_workspace(db, other.id)
    row = DocumentCheck(workspace_id=theirs.id, dataset_id=shop.id, user_id=other.id, title="t", body="b", result={})
    db.add(row)
    await db.commit()
    assert (await client.get(f"/api/documents/{row.id}")).status_code == 404
    assert (await client.delete(f"/api/documents/{row.id}")).status_code == 404
    assert (await client.get("/api/documents")).json() == []


async def test_private_columns_stay_out_of_what_an_assistant_gets(db, load, test_user, fake_ai):
    import polars as pl

    from app.models import Workspace
    from app.services.mcp_tools import TOOLS

    ds = await load(pl.DataFrame({
        "customer_email": [f"a{i}@example.com" for i in range(20)], "spend": [float(i) for i in range(20)],
    }))
    ws = await db.get(Workspace, ds.workspace_id)
    fake_ai.requests.clear()
    fake_ai.replies = [scripted("SELECT MAX(LENGTH(\"customer_email\")) FROM data")]
    out = await TOOLS["check_figures"].run(db, test_user, ws, {"dataset_id": str(ds.id), "text": "The longest is 5,000."})
    assert out["figures"][0]["status"] == "unknown" and "read_as" not in out["figures"][0]
    fake_ai.replies = [scripted('SELECT SUM("spend") FROM data')]
    out = await TOOLS["check_figures"].run(db, test_user, ws, {"dataset_id": str(ds.id), "text": "Spend was 190.0 in all."})
    assert out["figures"][0]["status"] == "match" and out["figures"][0]["read_as"][0]["data_says"] == 190
    assert "a1@example.com" not in str([r.cacheable_prefix for r in fake_ai.requests])
