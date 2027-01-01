"""Where the rows behind an answer come from, and what happens when loading them goes wrong."""
from __future__ import annotations

import asyncio
import contextlib
import hashlib
import hmac
import json
import threading
import time
import uuid
from datetime import UTC, datetime, timedelta
from pathlib import Path

import httpx
import polars as pl
import pytest
import pytest_asyncio
from sqlalchemy import delete, event, func, select, text, update
from sqlalchemy.ext.asyncio import AsyncSession, async_sessionmaker

from app.config import settings
from app.models import Dashboard, Dataset, DocumentCheck, Insight, Investigation, Report
from app.services import (
    etl_service,
    insights_service,
    pipeline,
    privacy,
    query_service,
    recovery,
    sample_data,
)
from app.services.connectors import guard, postgres
from app.services.connectors.errors import SourceError
from app.utils.encryption import encrypt
from app.workers import eda_worker
from tests.data.shop import shop_frame

COUNT = "SELECT COUNT(*) FROM data"


@pytest_asyncio.fixture
async def sessions(test_engine, monkeypatch):
    """Background work opens its own session. Point it at the test database."""
    maker = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    monkeypatch.setattr(eda_worker, "AsyncSessionLocal", maker)
    return maker


@pytest.fixture
def queued(monkeypatch):
    from app.api import datasets

    calls = []

    async def fake(dataset_id):
        calls.append(dataset_id)

    monkeypatch.setattr(datasets, "run_eda_pipeline_impl", fake)
    return calls


@pytest_asyncio.fixture
async def source(shop, db, monkeypatch):
    """The shop as a connected database. Set `.frame` to change what it holds, or to an error."""
    class Source:
        frame: pl.DataFrame | Exception = shop_frame()
        reads = 0

    async def fetch(dataset):
        Source.reads += 1
        if isinstance(Source.frame, Exception):
            raise Source.frame
        return [(Source.frame, None)]

    async def clean(dataset, fetched):
        return fetched.pop()[0], {"warnings": [], "currency": {}}

    monkeypatch.setattr(etl_service, "fetch", fetch)
    monkeypatch.setattr(etl_service, "load_clean", clean)
    shop.source_type, shop.file_path = "postgres", None
    await db.commit()
    return Source


def stored(tmp_path) -> list[str]:
    return sorted(p.relative_to(tmp_path).as_posix() for p in Path(tmp_path).rglob("clean.parquet"))


# ── The saved copy ────────────────────────────────────────────────────


async def test_each_load_leaves_one_copy(load, shop, tmp_path):
    first = shop.clean_path
    assert stored(tmp_path) == [first]
    await load(shop_frame(extra_days=9), into=shop)
    assert shop.clean_path != first and stored(tmp_path) == [shop.clean_path]


async def test_a_cold_load_reads_the_copy_and_not_the_source(shop, source):
    before = (await query_service.run_sql(shop, "SELECT * FROM data")).rows
    query_service.evict_dataset(str(shop.id))
    source.frame = shop_frame().head(3)
    assert (await query_service.run_sql(shop, "SELECT * FROM data")).rows == before
    assert source.reads == 0


async def test_every_kind_of_column_survives_the_copy(load):
    df = pl.DataFrame({
        "day": [datetime(2026, 1, 1).date()] * 3, "at": [datetime(2026, 1, 1, 10, 30, 0, 5)] * 3,
        "ok": [True, False, None], "n": [1, 2, 3], "x": [0.1, None, 2.0], "s": ["a", "", "c"], "blank": [None] * 3,
    })
    ds = await load(df)
    asked = 'SELECT *, typeof("at"), typeof(ok), typeof(blank) FROM data'
    before = (await query_service.run_sql(ds, asked)).rows
    query_service.evict_dataset(str(ds.id))
    assert (await query_service.run_sql(ds, asked)).rows == before


async def test_a_caller_that_gives_up_does_not_waste_the_load(shop, monkeypatch):
    loads = []
    really_open = query_service._open_copy

    async def slow(*args):
        loads.append(args)
        await asyncio.sleep(0.2)
        return await really_open(*args)

    monkeypatch.setattr(query_service, "_open_copy", slow)
    query_service.evict_dataset(str(shop.id))
    with pytest.raises(TimeoutError):
        await asyncio.wait_for(query_service.preview(shop, 5), timeout=0.05)
    both = await asyncio.gather(query_service.preview(shop, 5), query_service.preview(shop, 5))
    assert [len(rows) for rows in both] == [5, 5] and len(loads) == 1


async def test_a_dataset_from_before_copies_is_loaded_once(shop, source, sessions, db):
    """Its source has a new column by now. Nobody may see that column's values through a model."""
    shop.clean_path = None
    await db.commit()
    query_service.evict_dataset(str(shop.id))
    source.frame = shop_frame().with_columns((pl.col("order_id") + "@mail.test").alias("contact"))
    loaded = shop.last_refreshed
    assert (await query_service.run_sql(shop, COUNT)).rows == [[len(source.frame)]]
    assert shop.last_refreshed > loaded  # so the receipt shows when these rows were read
    assert privacy.hidden_columns(shop) == ["contact"]
    safe = await privacy.for_model(shop, "SELECT * FROM data LIMIT 2", await query_service.run_sql(shop, "SELECT * FROM data LIMIT 2"))
    assert safe.rows and "@mail.test" not in str(safe.rows)
    async with sessions() as other:
        row = await other.get(Dataset, shop.id)
        assert row.clean_path == shop.clean_path and row.sensitive_columns["contact"]["hidden"]
    query_service.evict_dataset(str(shop.id))
    await query_service.run_sql(shop, COUNT)
    assert source.reads == 1


async def test_a_request_that_started_before_a_reload_gets_the_new_rows(shop, source, sessions):
    async with sessions() as other:
        source.frame = shop_frame().head(200)
        await pipeline.refresh_dataset(other, await other.get(Dataset, shop.id), introduce=False)
    query_service.evict_dataset(str(shop.id))
    assert (await query_service.run_sql(shop, COUNT)).rows == [[200]]
    assert shop.row_count == 200


async def test_statements_cannot_change_the_shared_table(shop):
    before = (await query_service.run_sql(shop, COUNT)).rows
    for sql in ("DELETE FROM data", "WITH x AS (SELECT 1 AS a) MERGE INTO data USING x ON true WHEN MATCHED THEN DELETE"):
        with pytest.raises(query_service.QueryError):
            await query_service.run_sql(shop, sql)
    assert (await query_service.run_sql(shop, COUNT)).rows == before


async def test_a_second_database_takes_a_place_in_the_cache(shop, monkeypatch):
    built = []

    async def build():
        built.append(1)
        return query_service.open_sandbox(pl.DataFrame({"n": [1]}))

    monkeypatch.setattr(settings, "DUCKDB_CACHE_SIZE", 2)
    conn = await query_service.companion(shop, "masked", build)
    assert conn is await query_service.companion(shop, "masked", build) and len(built) == 1
    assert (await query_service.run_sql(shop, COUNT, conn=conn)).rows == [[1]]
    assert len(query_service._CONNECTIONS) == 2
    query_service.evict_dataset(str(shop.id))
    assert not any(str(shop.id) in key for key in query_service._CONNECTIONS)


# ── Loads that go wrong ───────────────────────────────────────────────


async def test_a_failed_refresh_changes_nothing(shop, source, sessions, db, tmp_path, monkeypatch):
    before = shop.clean_path, shop.last_refreshed, shop.pulse, shop.row_count

    async def broken(*args):
        raise RuntimeError("a bug")

    source.frame = shop_frame().head(200)
    monkeypatch.setattr(insights_service, "compute_pulse", broken)
    async with sessions() as other:
        with pytest.raises(RuntimeError):
            await pipeline.refresh_dataset(other, await other.get(Dataset, shop.id), introduce=False)
        await other.rollback()
    assert stored(tmp_path) == [before[0]]
    async with sessions() as other:
        row = await other.get(Dataset, shop.id)
        assert (row.clean_path, row.pulse, row.row_count) == (before[0], before[2], before[3])
        assert (await query_service.run_sql(row, COUNT)).rows == [[before[3]]]


async def test_hiding_a_column_beats_a_refresh_that_was_under_way(shop, source, sessions, monkeypatch):
    chosen = {"product": {"kind": "other", "source": "person", "hidden": True}}
    really_read = pipeline._read

    async def read(ds, fetched):
        out = await really_read(ds, fetched)
        async with sessions() as person:
            await person.execute(update(Dataset).where(Dataset.id == shop.id).values(sensitive_columns=chosen, eda_status="pending"))
            await person.commit()
        return out

    monkeypatch.setattr(pipeline, "_read", read)
    async with sessions() as job:
        with pytest.raises(pipeline.Superseded):
            await pipeline.refresh_dataset(job, await job.get(Dataset, shop.id), introduce=False)
        await job.rollback()
    async with sessions() as other:
        row = await other.get(Dataset, shop.id)
        assert row.sensitive_columns == chosen and row.eda_status == "pending"


async def test_a_refresh_never_undoes_a_reload_that_finished_meanwhile(shop, source, sessions, monkeypatch):
    """Both leave the status at "done", so only the copy shows that someone was faster."""
    really_read, nested = pipeline._read, []

    async def read(ds, fetched):
        out = await really_read(ds, fetched)
        if not nested:
            nested.append(1)
            async with sessions() as person:
                await person.execute(update(Dataset).where(Dataset.id == shop.id).values(clean_path="theirs", row_count=7))
                await person.commit()
        return out

    monkeypatch.setattr(pipeline, "_read", read)
    async with sessions() as job:
        with pytest.raises(pipeline.Superseded):
            await pipeline.refresh_dataset(job, await job.get(Dataset, shop.id), introduce=False)
        await job.rollback()
    async with sessions() as other:
        row = await other.get(Dataset, shop.id)
        assert (row.clean_path, row.row_count) == ("theirs", 7)


async def test_looking_for_private_values_does_not_stop_the_server(shop, source, sessions, monkeypatch):
    seen, really_refresh = [], privacy.refresh

    def refresh(ds, df):
        seen.append(threading.current_thread() is threading.main_thread())
        return really_refresh(ds, df)

    monkeypatch.setattr(privacy, "refresh", refresh)
    async with sessions() as other:
        await pipeline.refresh_dataset(other, await other.get(Dataset, shop.id), introduce=False)
    assert seen == [False]


SECRET = httpx.HTTPStatusError(
    "Client error '401 Unauthorized' for url 'https://api.example.com/x?key=sk-secret'",
    request=httpx.Request("GET", "https://api.example.com/x?key=sk-secret"), response=httpx.Response(401),
)


async def test_a_broken_source_is_reported_and_then_forgiven(shop, source, sessions, db, client):
    shop.refresh_cadence = "daily"
    await db.commit()
    figures, copy = shop.pulse, shop.clean_path
    source.frame = SECRET
    assert (await insights_service.run_for_cadence("daily"))["failed"] == 1
    listed = (await client.get("/api/sources")).json()[0]
    assert listed["eda_status"] == "done" and listed["source_error"].endswith(".")
    assert "sk-secret" not in listed["source_error"] and "example.com" not in listed["source_error"]
    await db.refresh(shop)
    assert shop.pulse == figures and shop.clean_path == copy

    source.frame = shop_frame(extra_days=2)
    assert (await insights_service.run_for_cadence("daily"))["failed"] == 0
    assert (await client.get(f"/api/sources/{shop.id}")).json()["source_error"] is None


async def test_the_schedule_brings_back_a_source_that_failed(shop, source, sessions, db):
    shop.refresh_cadence, shop.eda_status, shop.ai_summary = "daily", "failed", recovery.INTERRUPTED
    await db.commit()
    await insights_service.run_for_cadence("daily")
    await db.refresh(shop)
    assert shop.eda_status == "done" and shop.ai_summary != recovery.INTERRUPTED


@pytest_asyncio.fixture
async def silent(shop, db, monkeypatch):
    """A connected database that takes the sign-in and then never answers. `.set()` lets go of it."""
    let_go = threading.Event()

    def connect(cfg, addresses, seconds=0):
        let_go.wait(20)
        raise SourceError("It went away.")

    async def nowhere(cfg):
        return []

    monkeypatch.setattr(postgres, "_connect", connect)
    monkeypatch.setattr(postgres, "_addresses", nowhere)
    ds = Dataset(
        workspace_id=shop.workspace_id, user_id=shop.user_id, name="Quiet", source_type="postgres", eda_status="running",
        connection={"_encrypted": encrypt(json.dumps({"host": "db.example.com", "table": "orders", "password": "pw-sekret"}))},
    )
    db.add(ds)
    await db.commit()
    let_go.dataset = ds
    yield let_go
    let_go.set()


async def test_a_database_that_never_answers_holds_up_nobody_else(silent, sessions, load, monkeypatch):
    async with sessions() as one, sessions() as two:
        stuck = asyncio.create_task(pipeline.refresh_dataset(one, await one.get(Dataset, silent.dataset.id), introduce=False))
        await asyncio.sleep(0.2)
        other = await asyncio.wait_for(load(pl.DataFrame({"day": ["2026-01-01", "2026-01-02"], "sales": [1, 2]})), 10)
        assert other.row_count == 2 and not stuck.done()

        monkeypatch.setattr(guard, "_LOAD_WAIT", 0.05)  # a second source waits its turn, but not for ever
        with pytest.raises(query_service.DataUnavailable, match="Another source is still being read"):
            await pipeline.refresh_dataset(two, await two.get(Dataset, silent.dataset.id), introduce=False)
        silent.set()
        with pytest.raises(query_service.DataUnavailable, match="It went away"):
            await stuck
    async with guard.loading(uuid.uuid4()):  # the turn came back
        pass


async def test_a_workspace_has_one_place_in_the_queue_for_sources():
    """Or the slow sources of one workspace would all be read before anyone else's."""
    ours, theirs, done = uuid.uuid4(), uuid.uuid4(), []

    async def load(workspace_id, name):
        async with guard.loading(workspace_id):
            done.append(name)

    async with guard.loading(ours):
        waiting = asyncio.create_task(load(ours, "our second"))
        await asyncio.sleep(0)
        with pytest.raises(SourceError, match="Another source of this workspace is already waiting"):
            await load(ours, "our third")
        others = asyncio.create_task(load(theirs, "theirs"))
        await asyncio.sleep(0)
    await asyncio.gather(waiting, others)
    await load(ours, "ours, later")
    assert done == ["our second", "theirs", "ours, later"]


async def test_a_failed_load_does_not_carry_the_password_along(silent, sessions):
    """An error report includes the variables of every function on the way, for each error in the chain."""
    silent.set()
    async with sessions() as db:
        with pytest.raises(query_service.DataUnavailable) as caught:
            await pipeline.refresh_dataset(db, await db.get(Dataset, silent.dataset.id), introduce=False)
    error, seen = caught.value, ""
    while error:
        frame = error.__traceback__
        while frame:
            seen += repr(frame.tb_frame.f_locals) if "test_" not in frame.tb_frame.f_code.co_filename else ""
            frame = frame.tb_next
        error = error.__cause__ or (None if error.__suppress_context__ else error.__context__)
    assert "Quiet" in seen or "Dataset" in seen
    assert "pw-sekret" not in seen


async def test_first_analysis_says_why_it_failed(shop, source, sessions, db):
    shop.clean_path = None
    await db.commit()
    source.frame = SECRET
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "failed" and shop.ai_summary == shop.source_error
    assert "sk-secret" not in shop.ai_summary
    source.frame = shop_frame()
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "done" and shop.source_error is None and shop.last_scanned_at


class PanicException(BaseException):  # the name the Rust libraries give it
    pass


@pytest.mark.parametrize(("fault", "says"), [
    (PanicException("index out of bounds"), eda_worker.UNEXPECTED), (asyncio.CancelledError(), recovery.INTERRUPTED),
])
async def test_no_fault_leaves_a_dataset_running(shop, sessions, db, monkeypatch, fault, says):
    async def fail(*args, **kwargs):
        raise fault

    monkeypatch.setattr(pipeline, "refresh_dataset", fail)
    assert eda_worker.claim(str(shop.id))
    with contextlib.suppress(asyncio.CancelledError):  # a stopped task still has to stop
        await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert (shop.eda_status, shop.source_error) == ("done", says)  # it has the rows of the load before
    shop.clean_path = None
    await db.commit()
    with contextlib.suppress(asyncio.CancelledError):
        await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert (shop.eda_status, shop.ai_summary) == ("failed", says)
    assert eda_worker.claim(str(shop.id))
    eda_worker.release(str(shop.id))


async def asked(client, ds) -> int:
    return (await client.post("/api/queries/sql", json={"dataset_id": str(ds.id), "sql": COUNT})).status_code


@pytest.mark.parametrize("kind", ["postgres", "parquet"])
async def test_a_failed_reload_opens_what_was_there_before(client, shop, source, sessions, queued, db, kind):
    shop.source_type = kind
    await db.commit()
    before = shop.clean_path, shop.ai_summary, shop.kpis, shop.pulse
    source.frame = SECRET
    assert (await client.post(f"/api/sources/{shop.id}/reprocess")).status_code == 202
    assert await asked(client, shop) == 409
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "done" and shop.source_error.startswith("The source could not be read")
    assert (shop.clean_path, shop.ai_summary, shop.kpis, shop.pulse) == before
    assert await asked(client, shop) == 200
    source.frame = shop_frame()
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "done" and shop.source_error is None


async def test_new_rows_beside_old_figures_stay_closed(client, shop, source, sessions, db, monkeypatch):
    """The rows are saved before the figures are worked out. When those fail, the two do not agree."""
    async def broken(*args):
        raise RuntimeError("a bug")

    copy = shop.clean_path
    source.frame = shop_frame().head(200)
    with monkeypatch.context() as m:
        m.setattr(insights_service, "compute_pulse", broken)
        await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.clean_path != copy and shop.row_count == 200
    assert shop.eda_status == "failed" and shop.ai_summary == eda_worker.UNEXPECTED
    assert await asked(client, shop) == 409


@pytest.mark.parametrize("hide", [True, False])
async def test_a_reload_for_privacy_that_fails_opens_nothing(client, shop, source, sessions, queued, db, hide):
    """What is stored was worked out before the column was hidden. Trying again does not change that."""
    source.frame = SECRET
    res = await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"product": hide}})
    assert res.status_code == 202
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    for _ in range(2):  # the first load, and one more that someone asks for
        await db.refresh(shop)
        assert shop.eda_status == "failed" and shop.ai_summary.startswith("The source could not be read")
        assert await asked(client, shop) == 409
        assert (await client.post(f"/api/sources/{shop.id}/reprocess")).status_code == 202
        await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.execute(update(Dataset).values(eda_status="running"))
    await db.commit()
    await recovery.close_interrupted(db)  # nor does a restart
    await db.refresh(shop)
    assert shop.eda_status == "failed"

    source.frame = shop_frame()
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "done" and privacy.hidden_columns(shop) == (["product"] if hide else [])
    source.frame = SECRET  # once it has been applied, a failure is an ordinary one
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "done" and shop.source_error


async def test_a_summary_from_before_a_column_was_private_goes(client, shop, source, sessions, queued, db):
    assert shop.ai_summary
    assert (await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"product": True}})).status_code == 202
    assert (await client.get(f"/api/sources/{shop.id}")).json()["ai_summary"] is None
    await db.refresh(shop)
    shop.sensitive_columns, shop.eda_status, shop.ai_summary = {}, "done", "Most orders are for ann@mail.test."
    await db.commit()
    source.frame = shop_frame().with_columns((pl.col("product") + "@mail.test").alias("product"))
    async with sessions() as other:  # a scheduled load finds it by itself, and writes no new summary
        await pipeline.refresh_dataset(other, await other.get(Dataset, shop.id), introduce=False)
    await db.refresh(shop)
    assert privacy.hidden_columns(shop) == ["product"] and shop.ai_summary is None


async def test_a_fault_inside_polars_does_not_end_the_schedule(shop, source, sessions, db, monkeypatch, tmp_path):
    def fail(df):
        raise PanicException("index out of bounds")

    before = shop.clean_path
    monkeypatch.setattr(pipeline.eda_service, "compute_eda", fail)
    shop.refresh_cadence = "daily"
    await db.commit()
    assert (await insights_service.run_for_cadence("daily"))["failed"] == 1
    assert stored(tmp_path) == [before]


async def test_a_load_that_was_given_up_on_leaves_the_next_one_alone(shop, sessions, db, monkeypatch):
    """After a quarter of an hour a load counts as lost. If it does end, its failure says nothing about the new one."""
    async def slow(*args, **kwargs):
        eda_worker._loads[str(shop.id)] += 1  # someone else has it now
        raise RuntimeError("late")

    monkeypatch.setattr(pipeline, "refresh_dataset", slow)
    assert eda_worker.claim(str(shop.id))
    await eda_worker.run_eda_pipeline_impl(str(shop.id))
    await db.refresh(shop)
    assert shop.eda_status == "running" and not eda_worker.claim(str(shop.id))
    eda_worker.release(str(shop.id))


async def test_a_restart_closes_what_it_cut_off(shop, db):
    mine = {"workspace_id": shop.workspace_id, "user_id": shop.user_id}
    rows = [
        Report(**mine, name="r", status="generating"),
        Investigation(**mine, dataset_id=shop.id, title="t", status="queued"),
        Investigation(**mine, dataset_id=shop.id, title="t", status="running"),
        DocumentCheck(**mine, dataset_id=shop.id, title="t", body="b", status="running"),
    ]
    finished = Report(**mine, name="ok", status="done")
    stuck = Dataset(**mine, name="d", source_type="csv", eda_status="running")
    shop.eda_status, summary = "pending", shop.ai_summary  # a reload, so the load before is still there
    db.add_all([*rows, finished, stuck])
    await db.commit()
    assert await recovery.close_interrupted(db) == 6
    for row in [*rows, finished, stuck, shop]:
        await db.refresh(row)
    assert {(r.status, r.error) for r in rows} == {("failed", recovery.INTERRUPTED)}
    assert all(r.completed_at for r in rows)
    assert (stuck.eda_status, stuck.ai_summary) == ("failed", recovery.INTERRUPTED)
    assert finished.status == "done"
    assert (shop.eda_status, shop.source_error, shop.ai_summary) == ("done", recovery.INTERRUPTED, summary)
    assert await recovery.close_interrupted(db) == 0


# ── The schedule ──────────────────────────────────────────────────────


async def test_files_are_only_checked_after_a_new_load(shop, sessions, db, monkeypatch):
    seen = []
    really_scan = insights_service.scan_dataset

    async def scan(session, ds):
        seen.append(ds.id)
        return await really_scan(session, ds)

    monkeypatch.setattr(insights_service, "scan_dataset", scan)
    shop.refresh_cadence = "daily"
    await db.commit()
    first = await insights_service.run_for_cadence("daily")
    assert first["insights_created"] == 1 and seen == [shop.id]
    await insights_service.run_for_cadence("daily")
    assert seen == [shop.id]
    assert await db.scalar(select(func.count(Insight.id))) == 1


async def test_the_one_checked_longest_ago_goes_first(shop, sessions, db, monkeypatch):
    now, checked = datetime.now(UTC), []

    async def check(session, dataset_id):
        checked.append((await session.get(Dataset, dataset_id)).name)
        return 0

    monkeypatch.setattr(insights_service, "_check_one", check)
    for name, scanned in (("new", None), ("recent", now), ("old", now - timedelta(days=3))):
        db.add(Dataset(
            workspace_id=shop.workspace_id, user_id=shop.user_id, name=name, source_type="postgres",
            eda_status="done", refresh_cadence="weekly", last_scanned_at=scanned, last_refreshed=now,
        ))
    await db.commit()
    await insights_service.run_for_cadence("weekly", max_workspace_per_run=2)
    assert checked == ["new", "old"]


async def test_jobs_take_turns(monkeypatch):
    inside, most = 0, 0

    async def job(cadence, limit):
        nonlocal inside, most
        inside += 1
        most = max(most, inside)
        await asyncio.sleep(0.01)
        inside -= 1
        return {}

    monkeypatch.setattr(insights_service, "_run_for_cadence", job)
    await asyncio.gather(*(insights_service.run_for_cadence(c) for c in ("hourly", "daily", "weekly")))
    assert most == 1


async def test_a_signature_outlives_a_slow_start_but_works_once(anon_client, monkeypatch):
    from app.api import internal_cron
    from app.workers import insights_worker

    ran = []

    async def job(cadence):
        ran.append(cadence)

    monkeypatch.setattr(insights_worker, "run_insights_for_cadence_impl", job)
    monkeypatch.setattr(internal_cron, "_last_accepted", {})

    now = int(time.time())

    async def call(age):
        ts = str(now - age)
        signature = hmac.new(settings.CRON_HMAC_SECRET.encode(), f"daily:{ts}".encode(), hashlib.sha256).hexdigest()
        return await anon_client.post(
            "/api/internal/cron/insights/daily", headers={"X-Cron-Signature": signature, "X-Cron-Timestamp": ts}
        )

    assert (await call(300)).json()["status"] == "queued"
    assert (await call(300)).json()["status"] == "already_queued"
    assert (await call(900)).status_code == 401
    assert ran == ["daily"]


# ── The API ───────────────────────────────────────────────────────────


@pytest.mark.parametrize("status", ["pending", "running", "failed"])
async def test_no_preview_while_there_is_nothing_finished(client, shop, db, status):
    shop.eda_status = status
    await db.commit()
    res = await client.get(f"/api/sources/{shop.id}/preview")
    assert res.status_code == 409 and res.json()["detail"].endswith(".")


async def test_preview(client, shop):
    body = (await client.get(f"/api/sources/{shop.id}/preview?limit=3")).json()
    assert len(body["rows"]) == 3 and body["row_count_total"] == shop.row_count


async def test_the_upload_limit_is_stated(client, queued, monkeypatch):
    monkeypatch.setattr(settings, "MAX_UPLOAD_MB", 1)
    res = await client.post("/api/sources/upload", files={"file": ("big.csv", b"a,b\n" + b"1,2\n" * 300_000)})
    assert res.status_code == 413 and "larger than 1 MB" in res.json()["detail"] and queued == []


ZIP, OLE = b"PK\x03\x04", b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"


@pytest.mark.parametrize(("name", "body", "says"), [
    ("a.xlsx", b"<html>", "This file is named .xlsx but is not an Excel workbook. Save it again from Excel, or export it as CSV."),
    ("a.xlsx", ZIP + b"word/document.xml", "This file is named .xlsx but is not an Excel workbook. Save it again from Excel, or export it as CSV."),
    ("a.xlsx", OLE + "EncryptedPackage".encode("utf-16-le"),
     "This workbook is protected with a password. Remove the password in Excel, save it, and upload it again."),
    ("a.XLS", b"<table>", "This file is named .xls but is not an Excel workbook. Open it in Excel, save it as .xlsx, and upload that."),
    ("a.parquet", b"PAR1 cut short", "This file is named .parquet but is not a complete Parquet file. Write it again, or export it as CSV."),
    ("a.csv", ZIP + b"\0\0xl/workbook.xml",
     "This file is named .csv but does not hold plain text. Save it as CSV in the program it came from, and upload that."),
    ("a.csv", b"", "This file is empty. Save it again where it came from, then upload it."),
    ("notes.pdf", b"x", "This kind of file cannot be read here. Save it as CSV, Excel (.xlsx or .xls) or Parquet, then upload it."),
    ("data", b"x", "This kind of file cannot be read here. Save it as CSV, Excel (.xlsx or .xls) or Parquet, then upload it."),
])
async def test_a_refused_upload_says_what_is_wrong_and_what_to_do(client, queued, name, body, says):
    res = await client.post("/api/sources/upload", files={"file": (name, body)})
    assert res.status_code == 400 and res.json()["detail"] == says and queued == []


async def test_a_text_file_from_windows_is_accepted(client, queued):
    for body in ("naïve,b\n1,2\n".encode("utf-16"), "Café,b\n1,2\n".encode("cp1252")):
        res = await client.post("/api/sources/upload", files={"file": ("a.csv", body)})
        assert res.status_code == 201, res.text


async def test_a_file_too_large_to_unpack_says_so(client, shop, queued, db, tmp_path, monkeypatch):
    async def load(key):
        raise etl_service.TooLarge("This file has too many cells.")

    monkeypatch.setattr(etl_service, "load_dataset_dataframe", load)
    old = shop.file_path
    res = await client.post(f"/api/sources/{shop.id}/replace", files={"file": ("n.csv", b"a\n1\n")})
    assert res.status_code == 413 and "too many cells" in res.json()["detail"] and queued == []
    await db.refresh(shop)
    assert shop.file_path == old and not list(Path(tmp_path).rglob("n.csv"))


def loads_of(client, dataset_id):
    """The three requests that load a dataset again."""
    url = f"/api/sources/{dataset_id}"
    return [
        lambda: client.post(f"{url}/reprocess"),
        lambda: client.post(f"{url}/replace", files={"file": ("new.csv", b"a,b\n1,2\n")}),
        lambda: client.put(f"{url}/privacy", json={"hidden": {"product": True}}),
    ]


async def test_a_slow_load_is_never_joined_by_a_second(client, shop, queued, db):
    """`queued` never finishes, like a load on a slow server. How long ago the row was touched says nothing."""
    first, *others = loads_of(client, shop.id)
    assert (await first()).status_code == 202
    await db.execute(update(Dataset).values(updated_at=datetime.now(UTC) - timedelta(minutes=10)))
    await db.commit()
    for again in (first, *others):
        res = await again()
        assert res.status_code == 409 and "still being analysed" in res.json()["detail"]
    assert len(queued) == 1


@pytest.mark.parametrize("which", [0, 1, 2])
async def test_a_lost_load_can_be_retried_at_once(client, shop, queued, db, which):
    shop.eda_status = "running"  # so says the row, but nothing here is working on it
    await db.commit()
    assert (await loads_of(client, shop.id)[which]()).status_code == 202
    assert queued == [str(shop.id)]


async def test_two_requests_at_once_queue_one_load(client, shop, queued):
    first = loads_of(client, shop.id)[0]
    codes = [r.status_code for r in await asyncio.gather(first(), first())]
    assert sorted(codes) == [202, 409] and len(queued) == 1


async def test_a_load_that_hangs_does_not_block_for_ever(monkeypatch):
    now = 1000.0
    monkeypatch.setattr(eda_worker.time, "monotonic", lambda: now)
    monkeypatch.setattr(eda_worker, "_loads", {})
    assert eda_worker.claim("a") and not eda_worker.claim("a")
    now += eda_worker._HANGS_AFTER_S
    assert eda_worker.claim("a")


async def test_a_finished_load_makes_room_for_the_next(shop, source, sessions):
    for frame in (SECRET, shop_frame()):  # one that fails, one that works
        source.frame = frame
        assert eda_worker.claim(str(shop.id))
        await eda_worker.run_eda_pipeline_impl(str(shop.id))
    assert eda_worker.claim(str(shop.id))


async def test_a_refused_file_makes_room_too(client, shop, queued):
    res = await client.post(f"/api/sources/{shop.id}/replace", files={"file": ("new.csv", b"a,b\n")})
    assert res.status_code == 400 and "unchanged" in res.json()["detail"]
    assert (await loads_of(client, shop.id)[0]()).status_code == 202


@pytest.mark.parametrize("which", [0, 1, 2])
async def test_the_reason_for_a_failure_is_gone_during_the_next_try(client, shop, queued, db, which):
    shop.eda_status, shop.ai_summary = "failed", recovery.INTERRUPTED
    await db.commit()
    assert (await loads_of(client, shop.id)[which]()).status_code == 202
    detail = (await client.get(f"/api/sources/{shop.id}")).json()
    assert detail["eda_status"] == "pending" and detail["ai_summary"] is None


async def test_a_real_summary_stays_during_a_reload(client, shop, queued, db):
    before = shop.ai_summary
    assert before and (await loads_of(client, shop.id)[0]()).status_code == 202
    assert (await client.get(f"/api/sources/{shop.id}")).json()["ai_summary"] == before


@pytest_asyncio.fixture
async def public_board(client, shop):
    """A dashboard anyone can open, showing products."""
    sql = {"dataset_id": str(shop.id), "sql": "SELECT product, SUM(revenue) AS r FROM data GROUP BY 1"}
    query = (await client.post("/api/queries/sql", json=sql)).json()["query_id"]
    board = (await client.post("/api/dashboards", json={"name": "B"})).json()["id"]
    await client.put(f"/api/dashboards/{board}", json={"layout_json": [{"id": "w", "type": "chart", "query_id": query}]})
    shared = await client.post(f"/api/dashboards/{board}/share", json={})
    assert shared.status_code == 200, shared.text
    return uuid.UUID(board)


async def test_hiding_a_column_ends_what_is_public(client, shop, public_board, queued, db):
    res = (await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"product": True}})).json()
    assert res["links_closed"] == 1 and res["hidden"] == ["product"]
    assert not await db.scalar(select(Dashboard.is_public).where(Dashboard.id == public_board))


async def test_a_reload_that_finds_private_values_ends_it_too(load, shop, public_board, db):
    assert await db.scalar(select(Dashboard.is_public).where(Dashboard.id == public_board))
    await load(shop_frame().with_columns((pl.col("product") + "@mail.test").alias("product")), into=shop)
    assert privacy.hidden_columns(shop) == ["product"]
    assert not await db.scalar(select(Dashboard.is_public).where(Dashboard.id == public_board))


async def test_the_list_says_what_changed_and_loads_no_profile(client, load, shop, test_engine):
    only = (await client.get("/api/sources")).json()[0]
    newest = shop_frame()["order_date"].max().isoformat()
    assert only["newest_date"] == newest and only["changed"] is None and only["is_sample"] is False
    assert only["last_refreshed"] and only["updated_at"]

    await load(shop_frame().rename({"revenue": "net_sales"}), into=shop)
    asked = []

    def note(conn, cursor, statement, *rest):
        asked.append(statement)

    event.listen(test_engine.sync_engine, "before_cursor_execute", note)
    only = (await client.get("/api/sources")).json()[0]
    event.remove(test_engine.sync_engine, "before_cursor_execute", note)
    assert only["changed"]["severity"] == "critical" and only["changed"]["more"] >= 1
    assert "revenue" in only["changed"]["text"]
    assert asked and not any(c in s for s in asked for c in ("schema_info", "eda_report", "pulse"))
    detail = (await client.get(f"/api/sources/{shop.id}")).json()
    assert {k: detail[k] for k in only} == only


async def test_a_definition_that_stays_broken_is_reported_once(load, shop, db):
    for days in (0, 1, 2):
        await load(shop_frame(extra_days=days).drop("revenue"), into=shop)
    found = (await db.scalars(select(Insight).where(Insight.kind == "data_change"))).all()
    assert len(found) == 1


async def test_the_sample_is_known_by_its_file(client, queued, shop, db, tmp_path):
    made = (await client.post("/api/sources/sample")).json()["dataset_id"]
    url = f"/api/sources/{made}"
    assert (await client.patch(url, json={"name": "  My shop "})).json()["name"] == "My shop"
    assert (await client.get(url)).json()["is_sample"] is True
    assert (await client.get(url)).json()["name"] == "My shop"
    assert (await client.patch(url, json={"name": "  "})).status_code == 422
    ds = await db.get(Dataset, uuid.UUID(made))
    assert ds.file_path.endswith(sample_data.FILE_NAME)


async def test_delete_takes_the_files_along(client, shop, tmp_path):
    assert (await client.delete(f"/api/sources/{shop.id}")).status_code == 200
    assert not [p for p in Path(tmp_path).rglob("*") if p.is_file()]


async def test_a_delete_takes_a_copy_that_was_made_a_moment_ago(client, shop, db, sessions, tmp_path, monkeypatch):
    from app.api import datasets

    newest = await query_service.save_copy(shop, pl.DataFrame({"a": [1]}))
    really_find = datasets._find

    async def find(session, dataset_id, workspace):
        ds = await really_find(session, dataset_id, workspace)
        async with sessions() as load:  # a load that finishes just after the row was read
            await load.execute(update(Dataset).where(Dataset.id == shop.id).values(clean_path=newest))
            await load.commit()
        return ds

    monkeypatch.setattr(datasets, "_find", find)
    assert (await client.delete(f"/api/sources/{shop.id}")).status_code == 200
    assert newest not in stored(tmp_path)


async def test_replacing_a_dataset_that_is_deleted_meanwhile_leaves_no_file(client, shop, queued, sessions, tmp_path, monkeypatch):
    from app.api import datasets

    really_check = datasets._check_replacement

    async def check(key):
        await really_check(key)
        async with sessions() as other:
            await other.execute(delete(Dataset).where(Dataset.id == shop.id))
            await other.commit()

    monkeypatch.setattr(datasets, "_check_replacement", check)
    res = await loads_of(client, shop.id)[1]()
    assert res.status_code == 404 and queued == [] and not list(Path(tmp_path).rglob("new.csv"))


ADDS = {
    "upload": lambda c: c.post("/api/sources/upload", files={"file": ("new.csv", b"a,b\n1,2\n")}),
    "sample": lambda c: c.post("/api/sources/sample"),
    "database": lambda c: c.post("/api/sources/database", json={
        "source_type": "postgres", "name": "Shop", "host": "db.example.com", "port": 5432,
        "database": "shop", "username": "reader", "password": "x", "table": "orders"}),
    "web address": lambda c: c.post("/api/sources/api", json={"name": "Orders", "url": "https://example.com/orders"}),
}


def files(tmp_path) -> set[str]:
    return {p.as_posix() for p in Path(tmp_path).rglob("*") if p.is_file()}


@pytest.mark.parametrize("add", ADDS.values(), ids=ADDS)
async def test_a_workspace_holds_a_limited_number_of_datasets(client, shop, queued, db, tmp_path, monkeypatch, add):
    from app.api import datasets

    before = files(tmp_path)
    monkeypatch.setattr(datasets, "MOST_DATASETS", 1)
    res = await add(client)
    assert res.status_code == 409 and res.json()["detail"] == (
        "This workspace has 1 datasets, and 1 is the most it can hold. Delete one you no longer need, then add this one."
    )
    assert queued == [] and files(tmp_path) == before
    monkeypatch.setattr(datasets, "MOST_DATASETS", 2)
    assert (await add(client)).status_code == 201 and len(queued) == 1


async def test_an_upload_that_loses_the_last_place_leaves_no_file(client, shop, queued, tmp_path, monkeypatch):
    from app.api import datasets

    really_read = datasets._read_upload

    async def read(file):
        monkeypatch.setattr(datasets, "MOST_DATASETS", 1)  # someone else was faster
        return await really_read(file)

    before = files(tmp_path)
    monkeypatch.setattr(datasets, "_read_upload", read)
    assert (await ADDS["upload"](client)).status_code == 409
    assert queued == [] and files(tmp_path) == before


@pytest_asyncio.fixture
async def broken(db):
    """`await broken("DELETE")`: from then on the database refuses that on `datasets`."""
    postgres = db.bind.dialect.name == "postgresql"

    async def _break(what):
        if postgres:
            await db.execute(text(
                "CREATE FUNCTION refuse() RETURNS trigger LANGUAGE plpgsql AS $$ BEGIN RAISE EXCEPTION 'refused here'; END $$"
            ))
        does = "FOR EACH ROW EXECUTE FUNCTION refuse()" if postgres else "BEGIN SELECT RAISE(ABORT, 'refused here'); END"
        await db.execute(text(f"CREATE TRIGGER keep BEFORE {what} ON datasets {does}"))
        await db.commit()

    yield _break
    if postgres:  # it is the same database for every test
        await db.rollback()
        await db.execute(text("DROP FUNCTION IF EXISTS refuse CASCADE"))
        await db.commit()


@pytest.mark.parametrize("what", ["INSERT", "UPDATE"])
async def test_a_file_that_no_dataset_came_to_own_is_deleted(client, shop, queued, broken, tmp_path, what):
    before = files(tmp_path)
    await broken(what)
    with pytest.raises(Exception, match="refused here"):
        await (ADDS["upload"](client) if what == "INSERT" else loads_of(client, shop.id)[1]())
    assert queued == [] and files(tmp_path) == before


async def test_a_file_is_kept_when_its_dataset_was_saved_after_all(client, shop, queued, db, tmp_path, monkeypatch):
    """The connection broke just after the commit, so the request failed and the dataset is there."""
    async def commit_and_break(session):
        await really_commit(session)
        if (await session.scalar(select(func.count(Dataset.id)))) > 1:
            raise ConnectionError("gone")

    really_commit = AsyncSession.commit
    monkeypatch.setattr(AsyncSession, "commit", commit_and_break)
    with pytest.raises(ConnectionError):
        await ADDS["upload"](client)
    monkeypatch.undo()
    added = await db.scalar(select(Dataset.file_path).where(Dataset.name == "new.csv"))
    assert added and (Path(tmp_path) / added).exists()


async def test_a_delete_that_fails_keeps_the_files(client, shop, broken, tmp_path):
    clean, raw = shop.clean_path, shop.file_path
    await broken("DELETE")
    with pytest.raises(Exception, match="refused here"):
        await client.delete(f"/api/sources/{shop.id}")
    assert (Path(tmp_path) / raw).exists() and (Path(tmp_path) / clean).exists()


async def test_connected_sources_are_checked_daily_and_files_never(client, shop, queued):
    made = await client.post("/api/sources/api", json={"name": "Orders", "url": "https://example.com/orders"})
    url = f"/api/sources/{made.json()['dataset_id']}"
    assert (await client.get(url)).json()["refresh_cadence"] == "daily"
    assert (await client.put(f"{url}/cadence", json={"cadence": "manual"})).status_code == 200
    res = await client.put(f"/api/sources/{shop.id}/cadence", json={"cadence": "daily"})
    assert res.status_code == 409 and "newer one" in res.json()["detail"]


async def test_key_figures_read_as_whole_numbers(load):
    ds = await load(pl.DataFrame({"day": [datetime(2026, 1, d).date() for d in (1, 2, 3)], "revenue": [129.0, 129.0, 129.0]}))
    figures = {k["label"]: str(k["value"]) for k in ds.kpis}
    assert figures == {
        "Rows": "3", "Columns": "2", "Period": "01 Jan 2026 to 03 Jan 2026",
        "Total revenue": "387", "Average revenue per row": "129",
    }


async def test_a_table_too_wide_for_the_engine_says_so(shop, source, sessions, monkeypatch):
    """It has few cells, so it passes the file limits and only fails when DuckDB takes it in."""
    async def too_wide(ds, df):
        raise etl_service.TooLarge("This table has too many columns.")

    monkeypatch.setattr(query_service, "prime", too_wide)
    async with sessions() as other:
        with pytest.raises(query_service.DataUnavailable, match="too many columns"):
            await pipeline.refresh_dataset(other, await other.get(Dataset, shop.id), introduce=False)


async def test_a_database_that_will_not_list_its_tables(client, monkeypatch):
    from app.api import datasets

    async def connects(cfg):
        return True, "Connected."

    async def refuses(cfg):
        raise SourceError("This user may not list the tables.")

    monkeypatch.setattr(datasets.pg_conn, "test_connection", connects)
    monkeypatch.setattr(datasets.pg_conn, "list_tables", refuses)
    body = {"source_type": "postgres", "name": "Shop", "host": "db.example.com", "port": 5432,
            "database": "shop", "username": "reader", "password": "x", "table": "orders"}
    res = await client.post("/api/sources/database/test", json=body)
    assert res.status_code == 200, res.text
    assert res.json() == {"ok": False, "message": "This user may not list the tables.", "tables": None}
