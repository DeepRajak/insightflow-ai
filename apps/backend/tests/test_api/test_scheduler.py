"""The server's own schedule: what is due, once each, and never again after a restart."""
from __future__ import annotations

import asyncio
import contextlib
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select
from sqlalchemy.ext.asyncio import async_sessionmaker

from app import main
from app.config import settings
from app.models import Dataset, Workspace
from app.models.sharing import DeliveryChannel
from app.services import guest_service, insights_service
from app.workers import insights_worker, scheduler

EARLY = scheduler._EARLY


def ago(**gap) -> datetime:
    return datetime.now(UTC) - timedelta(**gap)


@pytest_asyncio.fixture(autouse=True)
async def sessions(test_engine, monkeypatch):
    maker = async_sessionmaker(bind=test_engine, expire_on_commit=False, autoflush=False)
    monkeypatch.setattr("app.database.session.AsyncSessionLocal", maker)
    return maker


@pytest.fixture
def checked(monkeypatch):
    """Which datasets were read, by name. Notes the time the way the real check does."""
    names = []

    async def check(session, dataset_id):
        ds = await session.get(Dataset, dataset_id)
        names.append(ds.name)
        ds.last_scanned_at = datetime.now(UTC)
        await session.commit()
        return 0

    monkeypatch.setattr(insights_service, "_check_one", check)
    return names


@pytest_asyncio.fixture
async def add(db, test_user):
    workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == test_user.id))

    async def _add(name, *, cadence="daily", kind="postgres", status="done", scanned=None, loaded=None):
        db.add(Dataset(
            workspace_id=workspace.id, user_id=test_user.id, name=name, source_type=kind, eda_status=status,
            refresh_cadence=cadence, last_scanned_at=scanned, last_refreshed=loaded,
        ))
        await db.commit()
        return workspace

    return _add


# ── What is due ───────────────────────────────────────────────────────


async def test_only_what_is_due_is_read_and_only_once(add, checked):
    await add("yesterday", scanned=ago(hours=25), loaded=ago(hours=25))
    await add("this morning", scanned=ago(hours=5), loaded=ago(hours=5))
    await add("reloaded by hand", scanned=ago(hours=30), loaded=ago(hours=1))
    await add("failed last night", status="failed", scanned=ago(hours=26), loaded=ago(days=3))
    await add("loading now", status="running", scanned=ago(hours=26))
    await add("only when asked", cadence="manual", scanned=ago(days=9))
    await add("weekly", cadence="weekly", scanned=ago(days=3))
    await add("hourly", cadence="hourly", scanned=ago(minutes=61), loaded=ago(minutes=61))
    await add("new file", kind="csv", loaded=ago(hours=1))
    await add("old file", kind="csv", scanned=ago(days=5), loaded=ago(days=6))
    await scheduler.one_pass()
    assert sorted(checked) == ["failed last night", "hourly", "new file", "yesterday"]

    # A restart has no memory of that, and needs none: the times are in the database.
    await scheduler.one_pass()
    assert len(checked) == 4


async def test_the_signed_request_and_the_clock_do_not_repeat_each_other(add, checked):
    await add("source", scanned=ago(hours=25), loaded=ago(hours=25))
    both = (insights_worker.run_insights_for_cadence_impl("daily"), scheduler.one_pass())
    await asyncio.gather(*both)
    await insights_worker.run_insights_for_cadence_impl("daily")
    assert checked == ["source"]


async def test_a_request_from_outside_may_come_a_little_early(add, checked):
    await add("source", scanned=ago(hours=21), loaded=ago(hours=21))
    await scheduler.one_pass()
    assert checked == []  # the clock asks again in an hour, and would otherwise move a check forward every day
    await insights_worker.run_insights_for_cadence_impl("daily")
    assert checked == ["source"]


async def test_one_workspace_does_not_hold_up_the_others(add, checked, monkeypatch):
    monkeypatch.setattr(insights_worker, "_MOST_PER_WORKSPACE", 2)
    for days in (2, 4, 3):
        await add(f"{days} days", scanned=ago(days=days))
    await scheduler.one_pass()
    assert checked == ["4 days", "3 days"]
    await scheduler.one_pass()
    assert checked == ["4 days", "3 days", "2 days"]


async def test_deliveries_go_out_once_a_day(add, db, monkeypatch):
    asked = []

    async def deliver_due(cadence):
        asked.append(cadence)
        return {}

    monkeypatch.setattr(insights_worker, "deliver_due", deliver_due)
    workspace = await add("source", cadence="manual")
    channel = DeliveryChannel(
        workspace_id=workspace.id, kind="slack", label="Slack", config="x", cadence="daily",
        last_checked_at=ago(hours=21),
    )
    db.add(channel)
    await db.commit()
    await scheduler.one_pass()
    assert asked == []
    channel.last_checked_at = ago(hours=24)
    await db.commit()
    await scheduler.one_pass()
    assert asked == ["daily"]
    # A failed one is tried again within the day. `deliver_due` knows how long to wait.
    channel.last_checked_at, channel.last_error = ago(hours=1), "Slack did not answer."
    await db.commit()
    asked.clear()
    await scheduler.one_pass()
    assert asked == ["hourly", "daily", "weekly"]


# ── The clock ─────────────────────────────────────────────────────────


async def test_one_job_that_fails_does_not_stop_the_others(monkeypatch, caplog):
    ran = []

    async def broken():
        raise RuntimeError("no")

    async def job(cadence, *, early):
        ran.append((cadence, early))
        if cadence == "hourly":
            raise RuntimeError("no")

    monkeypatch.setattr(guest_service, "remove_ended", broken)
    monkeypatch.setattr(insights_worker, "run_insights_for_cadence_impl", job)
    await scheduler.one_pass()
    assert ran == [("hourly", EARLY), ("daily", EARLY), ("weekly", EARLY)]
    assert "deleting old demos" in caplog.text and "hourly checks" in caplog.text


async def test_it_waits_first_then_repeats(monkeypatch):
    waits, passes = [], []

    async def sleep(seconds):
        waits.append(round(seconds))
        if len(waits) == 3:
            raise asyncio.CancelledError

    async def one():
        passes.append(1)

    monkeypatch.setattr(scheduler.asyncio, "sleep", sleep)
    monkeypatch.setattr(scheduler, "one_pass", one)
    with contextlib.suppress(asyncio.CancelledError):
        await scheduler._run()
    assert waits == [180, 3600, 3600] and len(passes) == 2


async def test_it_lives_as_long_as_the_server_and_can_be_switched_off(monkeypatch):
    async def nothing(db):
        return 0

    monkeypatch.setattr(main, "close_interrupted", nothing)

    def clocks():
        return [t for t in asyncio.all_tasks() if t.get_name() == "schedule"]

    async with main.lifespan(main.app):
        assert len(clocks()) == 1
    assert clocks() == []
    for name, value in (("IN_PROCESS_SCHEDULE", False), ("ENVIRONMENT", "test")):
        with monkeypatch.context() as m:
            m.setattr(settings, name, value)
            async with scheduler.running() as task:
                assert task is None and clocks() == []
