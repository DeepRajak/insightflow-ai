"""The Brief, the lists behind it, and the queue that long jobs wait in."""
from __future__ import annotations

import asyncio
import json
import uuid
from datetime import UTC, datetime, timedelta

import pytest
from sqlalchemy import event, select
from sqlalchemy.dialects.postgresql.asyncpg import dialect as asyncpg
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Dataset, DocumentCheck, Insight, Investigation
from app.services import brief_service, goal_service, query_service
from app.services.documents import service as documents
from app.services.investigation import service as investigations
from app.utils.lane import Lane


@pytest.fixture
def ago():
    return lambda **kw: datetime.now(UTC) - timedelta(**kw)


@pytest.fixture
def make(db, test_user):
    """Rows for the test workspace, without loading any data."""
    async def _make(model, **values):
        from app.models import Workspace

        home = await db.scalar(select(Workspace.id).where(Workspace.owner_id == test_user.id))
        base = {
            Dataset: {"user_id": test_user.id, "name": "Shop", "source_type": "csv", "eda_status": "done"},
            Insight: {"kind": "anomaly", "severity": "warning", "narrative": "Revenue fell", "evidence_data": {}, "delivered_via": []},
            Investigation: {"user_id": test_user.id, "title": "t", "status": "done", "params": {}, "steps": []},
            DocumentCheck: {"user_id": test_user.id, "title": "t", "status": "done", "body": "b", "result": {}},
        }[model]
        row = model(**{"workspace_id": home, **base, **values})
        db.add(row)
        await db.commit()
        return row

    return _make


@pytest.fixture
def reads(test_engine):
    """The statements sent to the database, and how much JSON came back."""
    class Seen:
        sql: list[str] = []
        json_chars = 0

        def clear(self):
            self.sql, self.json_chars = [], 0

    seen = Seen()
    seen.clear()

    def note(conn, cursor, statement, *rest):
        seen.sql.append(statement)

    def weigh(text):
        seen.json_chars += len(text)
        return json.loads(text)

    def forget():  # SQLAlchemy keeps the reader it first used for a column
        dialect._type_memos.clear()
        test_engine.sync_engine.clear_compiled_cache()

    dialect = test_engine.sync_engine.dialect
    before, dialect._json_deserializer = dialect._json_deserializer, weigh
    forget()
    event.listen(test_engine.sync_engine, "before_cursor_execute", note)
    yield seen
    event.remove(test_engine.sync_engine, "before_cursor_execute", note)
    dialect._json_deserializer = before
    forget()


# ── What is read ──────────────────────────────────────────────────────


async def test_only_what_is_shown_is_read(client, make, reads, db):
    big = {"rows": ["x" * 100] * 300}  # about 30 KB, like a real write-up
    pulse = {"metrics": [{"key": "revenue", "label": "Revenue"}], "period": {"label": "May"}}
    ds = await make(Dataset, eda_report=big, schema_info=big, kpis=[big], cleaning_report={"warnings": ["Two blanks"], "log": big}, pulse=pulse)
    for i in range(8):
        found = await make(Insight, dataset_id=ds.id, evidence_sql="x" * 1000)
        await make(Investigation, dataset_id=ds.id, insight_id=found.id, result={**big, "verdict": "solid"}, steps=[big], title=f"t{i}")
        await make(DocumentCheck, dataset_id=ds.id, body="x" * 20_000, result={"counts": {"match": 1}, "figures": [big]})

    reads.clear()
    brief = (await client.get("/api/brief")).json()
    assert brief["lead"]["investigation_title"] in {f"t{i}" for i in range(8)} and brief["investigations"][0]["verdict"] == "solid"
    assert brief["attention"][0]["text"] == "Two blanks" and brief["pulse"][0]["metrics"][0]["key"] == "revenue"
    assert 0 < reads.json_chars < 2000

    listed = (await client.get("/api/investigations")).json()
    assert len(listed) == 8 and {(i["verdict"], i["started_by"]) for i in listed} == {("solid", "Test User")}
    checks = (await client.get("/api/documents")).json()
    assert len(checks) == 8 and checks[0]["counts"] == {"match": 1}
    assert 0 < reads.json_chars < 4000
    seen = list(reads.sql)
    reads.clear()
    await db.execute(select(Investigation).execution_options(populate_existing=True))
    assert reads.json_chars > 400_000  # whole rows, as before: this shows that the count above counts
    for column in ("eda_report", "schema_info", "kpis", ".steps", ".body"):
        assert not any(column in statement for statement in seen), column
    assert sum("evidence_sql" in statement for statement in seen) == 1  # the query under each finding of the Brief


@pytest.mark.parametrize("query", [
    lambda: investigations.summaries().where(investigations.not_abandoned()),
    lambda: documents.summaries().where(documents.not_abandoned()),
    lambda: select(Insight.id).order_by(*brief_service._order()),
    lambda: select(Dataset.pulse[("metrics", 0, "key")].as_string(), Dataset.cleaning_report["warnings"]),
])
def test_the_same_queries_are_postgres(query):
    """The tests run on SQLite. This at least shows what production is sent."""
    sql = str(query().compile(dialect=asyncpg()))
    assert "JSON_EXTRACT" not in sql and "JSON_QUOTE" not in sql
    if "verdict" in sql:
        assert "result ->> $" in sql


# ── What is said ──────────────────────────────────────────────────────


async def test_old_problems_do_not_hide_new_ones(client, make, ago):
    ds = await make(Dataset)
    for i in range(9):
        await make(Insight, dataset_id=ds.id, severity="critical", narrative=f"old {i}", created_at=ago(days=10))
    await make(Insight, dataset_id=ds.id, severity="info", narrative="note")
    await make(Insight, dataset_id=ds.id, severity="warning", narrative="warning")
    await make(Insight, dataset_id=ds.id, severity="warning", narrative="data", kind="data_change")
    brief = (await client.get("/api/brief")).json()
    said = [brief["lead"]["text"]] + [s["text"] for s in brief["stories"]]
    assert said[:3] == ["data", "warning", "note"]  # today's, the worst first, the data itself before the rest
    assert len(said) == brief_service.SHOWN and all(t.startswith("old") for t in said[3:])
    assert brief["more_findings"] == 12 - brief_service.SHOWN


async def test_a_source_that_stopped_working_is_named(client, make):
    ds = await make(Dataset, name="Orders", source_type="postgres", source_error="The database refused the password.")
    await make(Dataset, name="Never worked", eda_status="failed", ai_summary="No such table.", source_error="No such table.")
    brief = (await client.get("/api/brief")).json()
    assert brief["sources"] == [{"id": str(ds.id), "name": "Orders", "error": "The database refused the password."}]
    assert [(a["dataset_name"], a["text"]) for a in brief["attention"]] == [("Never worked", "No such table.")]
    text = (await client.get("/api/delivery/preview")).json()["text"]
    assert "Orders: The database refused the password." in text


async def test_interrupted_work_does_not_count_as_running(client, make, ago):
    ds = await make(Dataset)
    stuck = await make(Dataset, name="Stuck", eda_status="running", updated_at=ago(hours=2))
    alive = await make(Dataset, name="Alive", eda_status="running")
    dead = await make(Investigation, dataset_id=ds.id, status="running", created_at=ago(hours=1))
    waiting = await make(Investigation, dataset_id=ds.id, status="queued", created_at=ago(hours=1))
    fresh = await make(Investigation, dataset_id=ds.id, status="running")
    investigations.LANE.jobs.add(waiting.id)  # a long queue is not a stopped one
    try:
        brief = (await client.get("/api/brief")).json()
        listed = {i["id"]: i["status"] for i in (await client.get("/api/investigations")).json()}
    finally:
        investigations.LANE.jobs.clear()
    assert [p["dataset_id"] for p in brief["processing"]] == [str(alive.id)]
    assert [a["dataset_id"] for a in brief["attention"]] == [str(stuck.id)]
    assert {i["id"] for i in brief["investigations"]} == {str(waiting.id), str(fresh.id)}
    assert listed == {str(dead.id): "failed", str(waiting.id): "queued", str(fresh.id): "running"}
    one = (await client.get(f"/api/investigations/{dead.id}")).json()
    assert one["status"] == "failed" and "Run it again" in one["error"]


async def test_the_best_investigation_is_linked(client, make, ago):
    ds = await make(Dataset)
    found = await make(Insight, dataset_id=ds.id)
    alone = await make(Insight, dataset_id=ds.id)
    await make(Investigation, dataset_id=ds.id, insight_id=found.id, title="older", created_at=ago(hours=3))
    done = await make(Investigation, dataset_id=ds.id, insight_id=found.id, title="newer", created_at=ago(hours=2))
    await make(Investigation, dataset_id=ds.id, insight_id=found.id, status="running", created_at=ago(minutes=1))
    await make(Investigation, dataset_id=ds.id, insight_id=alone.id, status="failed")
    items = {i["id"]: i["investigation_id"] for i in (await client.get("/api/insights")).json()}
    assert items == {str(found.id): str(done.id), str(alone.id): None}


# ── Findings ──────────────────────────────────────────────────────────


async def test_dismiss_and_snooze_can_be_undone(client, make):
    ds = await make(Dataset)
    found = await make(Insight, dataset_id=ds.id)
    for action, body in (("dismiss", None), ("snooze", {"days": 3})):
        assert (await client.post(f"/api/insights/{found.id}/{action}", json=body)).status_code == 200
        assert (await client.get("/api/insights/unread/count")).json() == {"count": 0}
        assert (await client.post(f"/api/insights/{found.id}/restore")).json() == {"status": "restored"}
        assert (await client.get("/api/brief")).json()["lead"]["id"] == str(found.id)
    assert (await client.post(f"/api/insights/{uuid.uuid4()}/restore")).status_code == 404


async def test_the_count_is_one_cheap_query(client, make, ago, reads):
    ds = await make(Dataset)
    await make(Insight, dataset_id=ds.id, created_at=ago(days=2))
    await make(Insight, dataset_id=ds.id)
    reads.clear()
    assert (await client.get("/api/insights/unread/count")).json() == {"count": 2}
    about = [s for s in reads.sql if "insights" in s]
    assert len(about) == 1 and "count(insights.id)" in about[0] and "narrative" not in about[0]
    for since in (ago(days=1).isoformat(), ago(days=1).replace(tzinfo=None).isoformat()):
        assert (await client.get("/api/insights/unread/count", params={"since": since})).json() == {"count": 1}
        assert len((await client.get("/api/insights", params={"since": since})).json()) == 1
    assert len((await client.get("/api/insights", params={"limit": -5})).json()) == 1


# ── The queue ─────────────────────────────────────────────────────────


async def test_jobs_take_turns_in_order_and_a_stuck_one_ends():
    lane, log = Lane(seconds=0.2), []

    async def job(name, seconds):
        key = uuid.uuid4()
        async with lane.turn(key):
            assert key in lane.jobs
            log.append(f"{name} starts")
            await asyncio.sleep(seconds)
            log.append(f"{name} ends")

    results = await asyncio.gather(job("a", 0.01), job("b", 5), job("c", 0), return_exceptions=True)
    assert log == ["a starts", "a ends", "b starts", "c starts", "c ends"]
    assert isinstance(results[1], TimeoutError) and not lane.jobs


async def test_a_second_click_follows_the_first(client, make, monkeypatch):
    started = []

    async def record(investigation_id):
        started.append(investigation_id)

    monkeypatch.setattr(investigations, "run_investigation_impl", record)
    ds = await make(Dataset)

    async def start(**choices):
        return await client.post("/api/investigations", json={"dataset_id": str(ds.id), **choices})

    first, again = await start(metric="revenue"), await start(metric="revenue")
    assert again.status_code == 202 and again.json()["id"] == first.json()["id"] and len(started) == 1
    for n in range(1, investigations.MAX_OPEN):
        assert (await start(metric=f"m{n}")).status_code == 202
    full = await start(metric="one_more")
    assert full.status_code == 409 and "already waiting" in full.json()["detail"]
    one = (await client.get(f"/api/investigations/{first.json()['id']}")).json()
    assert one["params"] == {"metric": "revenue", "compare_to": "previous"} and one["insight_id"] is None


async def test_a_deleted_investigation_stops(client, make, db, test_engine, monkeypatch):
    from app.database import session

    monkeypatch.setattr(session, "AsyncSessionLocal", async_sessionmaker(bind=test_engine, expire_on_commit=False))
    ds = await make(Dataset)
    row = await make(Investigation, dataset_id=ds.id, status="queued")
    worked = []

    async def work(db, row):
        worked.append(row.id)

    monkeypatch.setattr(investigations, "_work", work)
    async with investigations.LANE.turn(uuid.uuid4()):  # something else is running
        job = asyncio.create_task(investigations.run_investigation_impl(str(row.id)))
        for _ in range(100):
            await asyncio.sleep(0.01)
            if row.id in investigations.LANE.jobs:
                break
        assert (await client.delete(f"/api/investigations/{row.id}")).status_code == 200
    await job
    assert worked == [] and not investigations.LANE.jobs


@pytest.mark.parametrize(("status", "says"), [("failed", "run it again"), ("running", "Try again in a moment")])
async def test_a_dataset_that_is_not_ready_says_what_to_do(client, make, status, says):
    ds = await make(Dataset, eda_status=status)
    for path, body in (
        ("/api/investigations", {"dataset_id": str(ds.id)}),
        ("/api/documents", {"dataset_id": str(ds.id), "text": "Revenue was 5,000."}),
        ("/api/goals", {"dataset_id": str(ds.id), "metric": "revenue", "grain": "week", "target": 5}),
        (f"/api/insights/run?dataset_id={ds.id}", None),
    ):
        res = await client.post(path, json=body)
        assert res.status_code == 409 and says in res.json()["detail"], path


async def test_rows_that_cannot_be_loaded_do_not_spoil_a_goal(client, shop, monkeypatch):
    body = {"dataset_id": str(shop.id), "metric": "revenue", "grain": "month", "target": 200000}
    goal = (await client.post("/api/goals", json=body)).json()

    async def gone(*args, **kwargs):
        raise query_service.DataUnavailable("The rows of this dataset could not be loaded. Try again in a minute.")

    monkeypatch.setattr(goal_service, "measure_progress", gone)
    res = await client.put(f"/api/goals/{goal['id']}", json={"target": 1})
    assert res.status_code == 503 and "could not be loaded" in res.json()["detail"]
    kept = (await client.get("/api/goals")).json()[0]
    assert kept["target"] == 200000 and kept["progress"]["status"] == goal["progress"]["status"]


# ── Words ─────────────────────────────────────────────────────────────


@pytest.mark.parametrize(("change", "kind", "want"), [
    (-1300, "sum", "West fell by more than the total did (-1,300), because other areas rose."),
    (1300, "sum", "West rose by more than the total did (+1,300), because other areas fell."),
    (-1300, "ratio", "West moved it by -1,300, more than the whole change, because other areas pulled the other way."),
])
def test_an_area_that_moved_more_than_the_total(change, kind, want):
    from app.services.investigation.story import _biggest_part

    result = {"scope": {"format": "number", "currency": "", "kind": kind}}
    assert _biggest_part(result, {"segment": "West", "contribution": change, "share": 130}).replace("−", "-") == want


# ── When it was found ─────────────────────────────────────────────────


async def test_a_finding_is_dated_when_it_is_saved(make, db):
    """Postgres' own now() is the start of the transaction. A scan can take minutes, and a delivery that
    went out meanwhile would take the finding for one it had already sent."""
    ds = await make(Dataset)
    before = datetime.now(UTC)
    found = await make(Insight, dataset_id=ds.id)
    await db.refresh(found)
    assert before <= found.created_at.replace(tzinfo=UTC) <= datetime.now(UTC)


# ── A long question ───────────────────────────────────────────────────


async def test_a_question_as_long_as_the_chat_allows_can_be_investigated(client, make, monkeypatch):
    async def nothing(investigation_id):
        return None

    monkeypatch.setattr(investigations, "run_investigation_impl", nothing)
    ds = await make(Dataset)
    question = ("Why did revenue fall in the West last week? " * 60)[:2000]
    made = await client.post("/api/investigations", json={"dataset_id": str(ds.id), "question": question})
    assert made.status_code == 202
    assert len(made.json()["title"]) <= 200 and made.json()["title"].endswith("...")
    one = (await client.get(f"/api/investigations/{made.json()['id']}")).json()
    assert one["question"] == question
    longer = await client.post("/api/investigations", json={"dataset_id": str(ds.id), "question": question + "?"})
    assert longer.status_code == 422
