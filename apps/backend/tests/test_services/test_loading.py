"""Opening a dataset's rows: datasets from before saved copies, how many databases are held, and sharing one build."""
from __future__ import annotations

import asyncio
import uuid
from types import SimpleNamespace

import polars as pl
import pytest
import pytest_asyncio
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.config import settings
from app.models import Dataset
from app.services import etl_service, pipeline, privacy, query_service
from app.services.query_service import DataUnavailable
from app.utils.heavy import heavy_work
from tests.data.shop import shop_frame
from tests.test_services.test_privacy import people_frame

COUNT = "SELECT COUNT(*) FROM data"


@pytest_asyncio.fixture
async def sessions(test_engine, monkeypatch):
    maker = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    return maker


@pytest_asyncio.fixture
async def old(shop, sessions, db):
    """A dataset as it was before the update: analysed, with no saved copy of its rows."""
    shop.clean_path = None
    await db.commit()
    query_service.evict_dataset(str(shop.id))
    return shop


# ── The first question after the update ───────────────────────────────


async def test_an_old_dataset_answers_everyone_after_one_load(old, sessions, monkeypatch):
    loads = []
    really_fetch = etl_service.fetch

    async def fetch(ds):
        loads.append(ds.id)
        await asyncio.sleep(0.05)
        return await really_fetch(ds)

    monkeypatch.setattr(etl_service, "fetch", fetch)
    askers = []  # each request reads the row for itself
    for _ in range(3):
        async with sessions() as db:
            askers.append(await db.get(Dataset, old.id))
    answers = await asyncio.gather(*(query_service.run_sql(ds, COUNT) for ds in askers))
    assert [a.rows for a in answers] == [[[shop_frame().height]]] * 3 and len(loads) == 1
    assert len({ds.clean_path for ds in askers}) == 1 and askers[0].clean_path


@pytest.mark.parametrize("problem", [RuntimeError("a bug"), KeyError("x"), pipeline.Superseded("changed")])
async def test_an_old_dataset_that_cannot_be_loaded_is_a_503(old, client, monkeypatch, problem):
    async def broken(*args, **kwargs):
        raise problem

    monkeypatch.setattr(pipeline, "refresh_dataset", broken)
    res = await client.post("/api/queries/sql", json={"dataset_id": str(old.id), "sql": COUNT})
    assert res.status_code == 503 and "Try again in a minute" in res.json()["detail"]


async def test_a_load_that_was_overtaken_answers_from_the_newer_one(old, sessions, monkeypatch):
    really_refresh = pipeline.refresh_dataset

    async def overtaken(db, row, *, introduce):
        await db.commit()
        async with sessions() as other:
            await really_refresh(other, await other.get(Dataset, row.id), introduce=False)
        raise pipeline.Superseded("changed")

    monkeypatch.setattr(pipeline, "refresh_dataset", overtaken)
    assert (await query_service.run_sql(old, COUNT)).rows == [[shop_frame().height]]
    assert old.clean_path


async def test_a_deleted_dataset_says_so(old, sessions):
    async with sessions() as other:
        await other.delete(await other.get(Dataset, old.id))
        await other.commit()
    with pytest.raises(DataUnavailable, match="has been deleted"):
        await query_service.run_sql(old, COUNT)


# ── How many databases there are at once ──────────────────────────────


@pytest.fixture
def held(monkeypatch):
    """How many databases were kept at the moment each new one was built."""
    counts = []
    really_open = query_service.open_sandbox

    def open_sandbox(df):
        counts.append(len(query_service._CONNECTIONS))
        return really_open(df)

    query_service._CONNECTIONS.clear()
    monkeypatch.setattr(query_service, "open_sandbox", open_sandbox)
    monkeypatch.setattr(settings, "DUCKDB_CACHE_SIZE", 2)
    yield counts
    query_service._CONNECTIONS.clear()


async def test_room_is_made_before_a_database_is_built(held):
    for _ in range(4):
        await query_service.prime(SimpleNamespace(id=uuid.uuid4()), pl.DataFrame({"n": [1]}))
    assert held == [0, 1, 1, 1] and len(query_service._CONNECTIONS) == 2


async def test_room_is_made_before_a_saved_copy_is_read(shop, held, monkeypatch):
    for _ in range(2):
        await query_service.prime(SimpleNamespace(id=uuid.uuid4()), pl.DataFrame({"n": [1]}))
    during = []
    really_read = pl.read_parquet
    monkeypatch.setattr(pl, "read_parquet", lambda *a, **k: during.append(len(query_service._CONNECTIONS)) or really_read(*a, **k))
    await query_service.run_sql(shop, COUNT)
    assert during == [1]


async def test_two_questions_share_one_private_copy(load, held):
    ds = await load(people_frame())
    held.clear()
    sql = "SELECT customer_email FROM data LIMIT 1"
    both = await asyncio.gather(*(privacy.run_on_copy(ds, sql) for _ in range(2)))
    assert both[0].rows == both[1].rows and "PRIVATE_" in str(both[0].rows)
    assert held == [1]  # one build, beside the real table and nothing else


async def test_a_private_copy_waits_for_a_load_that_is_under_way(load):
    ds = await load(people_frame())
    async with heavy_work():
        asking = asyncio.create_task(privacy.run_on_copy(ds, "SELECT 1 AS a"))
        await asyncio.sleep(0.2)
        assert not asking.done()
    assert (await asyncio.wait_for(asking, 10)).rows == [[1]]


async def test_a_private_copy_of_a_dataset_that_is_not_open_does_not_wait_for_itself(load):
    """Opening the rows takes the same turn, and a turn inside a turn would never come."""
    ds = await load(people_frame())
    query_service.evict_dataset(str(ds.id))
    assert (await asyncio.wait_for(privacy.run_on_copy(ds, "SELECT 1 AS a"), 10)).rows == [[1]]
