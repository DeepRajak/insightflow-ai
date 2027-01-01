"""Work that goes on after the answer: what it holds while it waits, and two of the same at once."""
from __future__ import annotations

import asyncio
import contextlib

import pytest
import pytest_asyncio
from httpx import ASGITransport, AsyncClient
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import async_sessionmaker, create_async_engine
from sqlalchemy.pool import AsyncAdaptedQueuePool

from app.api import datasets, insights
from app.main import app
from app.models import Base, Dataset, Insight, Investigation, Workspace
from app.services import insights_service, pdf_service
from app.services.auth_service import create_user
from app.services.documents import service as documents
from app.services.investigation import service as investigations
from app.utils.jwt import create_access_token
from app.utils.scan_lock import _locks, one_scan
from app.workers import eda_worker, report_worker


@pytest_asyncio.fixture
async def served(tmp_path, monkeypatch):
    """The app with its own `get_db` and a pool that counts, like the one in production."""
    engine = create_async_engine(f"sqlite+aiosqlite:///{tmp_path / 'app.db'}", poolclass=AsyncAdaptedQueuePool)
    async with engine.begin() as conn:
        await conn.run_sync(Base.metadata.create_all)
    maker = async_sessionmaker(bind=engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    async with maker() as db:
        user = await create_user(db, name="Ann", email="ann@example.com", password="testpassword123")
        home = await db.scalar(select(Workspace.id).where(Workspace.owner_id == user.id))
        mine = {"workspace_id": home, "user_id": user.id}
        ds = Dataset(**mine, name="Shop", source_type="csv", file_path="x/a.csv", eda_status="done")
        db.add(ds)
        await db.flush()
        finding = Investigation(**mine, dataset_id=ds.id, title="t", status="done", params={}, steps=[], result={"verdict": "v"})
        db.add(finding)
        await db.commit()
    headers = {"Authorization": f"Bearer {create_access_token(str(user.id))}"}
    async with AsyncClient(transport=ASGITransport(app=app), base_url="http://test", headers=headers) as client:
        yield client, engine.sync_engine.pool, ds.id, finding.id
    await engine.dispose()


@pytest.mark.parametrize("which", ["investigation", "document", "report", "upload", "sample", "web address", "reload", "scan"])
async def test_a_job_does_not_hold_the_connection_of_the_request(served, monkeypatch, which):
    """Jobs wait for each other, so each one that did would take a connection from the site for minutes."""
    client, pool, dataset_id, finding_id = served
    held = []

    async def job(*args):
        held.append(pool.checkedout())

    @contextlib.asynccontextmanager
    async def scanning(_):
        held.append(pool.checkedout())
        yield

    async def nothing(*args):
        return None

    async def its_dataset(db, row):
        return await db.get(Dataset, dataset_id)

    monkeypatch.setattr(investigations, "run_investigation_impl", job)
    monkeypatch.setattr(documents, "run_impl", job)
    monkeypatch.setattr(report_worker, "generate_pdf_report_impl", job)
    monkeypatch.setattr(pdf_service, "check_investigation", its_dataset)
    monkeypatch.setattr(datasets, "run_eda_pipeline_impl", job)
    monkeypatch.setattr(insights, "one_scan", scanning)
    monkeypatch.setattr(insights_service, "scan_dataset", nothing)
    about = {"dataset_id": str(dataset_id)}
    res = await {
        "investigation": lambda: client.post("/api/investigations", json=about),
        "document": lambda: client.post("/api/documents", json=about | {"text": "Revenue was 5,000."}),
        "report": lambda: client.post("/api/reports", json={"investigation_id": str(finding_id)}),
        "upload": lambda: client.post("/api/sources/upload", files={"file": ("a.csv", b"a\n1\n")}),
        "sample": lambda: client.post("/api/sources/sample"),
        "web address": lambda: client.post("/api/sources/api", json={"name": "O", "url": "https://example.com/o"}),
        "reload": lambda: client.post(f"/api/sources/{dataset_id}/reprocess"),
        "scan": lambda: client.post("/api/insights/run", params=about),
    }[which]()
    eda_worker._loads.clear()
    assert res.status_code in (201, 202), res.text
    assert held == [0]


async def test_two_scans_at_once_report_a_finding_once(shop, sessions, db, monkeypatch):
    monkeypatch.setattr(insights_service, "detect", lambda values: {"kind": "anomaly", "severity": "warning", "change_pct": 9.0})
    really_look = insights_service._look_for_changes

    async def slow(*args):
        found = await really_look(*args)
        await asyncio.sleep(0.1)  # looked up, and not saved yet
        return found

    monkeypatch.setattr(insights_service, "_look_for_changes", slow)

    async def scan():
        async with one_scan(shop.id), sessions() as own:
            return await insights_service.scan_dataset(own, await own.get(Dataset, shop.id))

    first, second = await asyncio.gather(scan(), scan())
    assert bool(first) != bool(second)
    prints = (await db.execute(
        select(Insight.fingerprint, func.count()).where(Insight.dataset_id == shop.id).group_by(Insight.fingerprint)
    )).all()
    assert prints and {n for _, n in prints} == {1}
    assert str(shop.id) not in _locks  # forgotten once nobody needs it
    assert one_scan(shop.id) is not one_scan("another")


async def test_a_load_waits_for_a_scan_of_the_same_dataset(shop, sessions, db, monkeypatch):
    scanned = []

    async def scan(own, ds):
        scanned.append(ds.id)

    async def load(*args, **kwargs):
        return None

    monkeypatch.setattr(insights_service, "scan_dataset", scan)
    monkeypatch.setattr(eda_worker.pipeline, "refresh_dataset", load)
    async with one_scan(str(shop.id)):
        work = asyncio.create_task(eda_worker.run_eda_pipeline_impl(str(shop.id)))
        await asyncio.sleep(0.1)
        assert not scanned and not work.done()
    await work
    assert scanned == [shop.id]


@pytest_asyncio.fixture
async def sessions(test_engine, monkeypatch):
    maker = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    monkeypatch.setattr(eda_worker, "AsyncSessionLocal", maker)
    return maker
