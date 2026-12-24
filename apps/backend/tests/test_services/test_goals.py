"""Goals: the forecast has to be right about itself."""
from __future__ import annotations

import random
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from sqlalchemy import select

from app.models import Goal, Insight
from app.services import goal_service as gs
from app.services.profile import build_profile
from tests.data.shop import shop_frame


def test_weekday_pattern_is_carried_forward():
    # Weekdays sell 10, weekends 0. Four weeks from a Monday.
    days = ([10.0] * 5 + [0.0] * 2) * 4
    assert gs._rest(days, 28, 7, 0) == 50
    assert gs._rest(days, 26, 2, 5) == 0  # the days left are a weekend


def test_replay_only_uses_what_was_known_then():
    first = date(2026, 1, 5)
    days = [10.0] * 70 + [100.0] * 7  # a jump nobody could have seen coming
    out = gs.replay(days, first, first + timedelta(days=77), 3, "week")
    assert out[0]["actual"] == 700 and out[0]["forecast"] == pytest.approx(300 + 10 * 4, abs=60)
    assert all(r["off_pct"] == pytest.approx(0) for r in out[1:])


@pytest.mark.parametrize(("so_far", "target", "direction", "left", "low", "high", "want"), [
    (100, 100, "at_least", 5, 1, 2, "met"),
    (50, 100, "at_least", 0, None, None, "missed"),
    (50, 100, "at_least", 5, 101, 120, "on_track"),
    (50, 100, "at_least", 5, 80, 99, "behind"),
    (50, 100, "at_least", 5, 90, 110, "close"),
    (101, 100, "at_most", 5, 110, 120, "missed"),
    (100, 100, "at_most", 0, None, None, "met"),
    (50, 100, "at_most", 5, 80, 99, "on_track"),
    (50, 100, "at_most", 5, 101, 120, "behind"),
])
def test_judge(so_far, target, direction, left, low, high, want):
    assert gs.judge(so_far, target, direction, left, (low or 0 + (high or 0)) / 2, low, high) == want


def test_the_range_holds_as_often_as_it_says():
    """Over many made-up shops, the final total lands inside the range most of the time."""
    inside = total = 0
    for seed in range(120):
        rng = random.Random(seed)
        shape = [rng.uniform(0.5, 1.5) for _ in range(7)]
        days = [max(0.0, rng.gauss(100, 25)) * shape[i % 7] for i in range(26 * 7)]
        first, elapsed = date(2026, 1, 5), 3
        start = first + timedelta(weeks=25)
        known = days[: 25 * 7 + elapsed]
        forecast = sum(known[25 * 7:]) + gs._rest(known, len(known), 4, elapsed)
        misses = sorted(abs(r["off_pct"]) for r in gs.replay(known, first, start, elapsed, "week"))
        import math
        wide = misses[min(len(misses), math.ceil(0.8 * (len(misses) + 1))) - 1] / 100
        inside += abs(sum(days[25 * 7:]) - forecast) <= forecast * wide
        total += 1
    assert 0.72 <= inside / total <= 0.95


async def _measure(shop, **kw):
    return await gs.measure_progress(shop, build_profile(shop, []), **{
        "metric": "revenue", "grain": "month", "target": 100_000, "direction": "at_least", **kw,
    })


async def test_progress_matches_the_data(shop):
    df = shop_frame()
    last = df["order_date"].max()
    p = await _measure(shop)
    want = df.filter(pl.col("order_date") >= last.replace(day=1))["revenue"].sum()
    assert p["so_far"] == pytest.approx(want) and p["as_of"] == last.isoformat()
    assert p["low"] <= p["forecast"] <= p["high"] and p["replays"] >= 4
    assert p["days"][-1]["total"] == pytest.approx(want)
    from app.services import query_service

    assert (await query_service.run_sql(shop, p["sql"])).rows[0][0] == pytest.approx(want)


async def test_too_little_history_says_so(load):
    ds = await load(shop_frame().filter(pl.col("order_date") < date(2026, 2, 12)))
    p = await _measure(ds)
    assert p["low"] is None and p["status"] in ("likely", "unlikely")
    assert "not enough history" in p["note"]


async def test_monthly_records_are_not_forecast(load):
    df = pl.DataFrame({
        "order_date": [date(2025 + m // 12, m % 12 + 1, 3) for m in range(20)] * 3,
        "revenue": [100.0 + i for i in range(60)], "region": ["a", "b", "c"] * 20,
    })
    p = await _measure(await load(df))
    assert p["status"] == "waiting" and p["forecast"] is None


async def test_averages_cannot_have_goals(shop):
    with pytest.raises(gs.CannotTrack):
        await _measure(shop, metric="nope")


async def test_falling_behind_is_reported_once(load, shop, db):
    db.add(Goal(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id,
                metric="revenue", grain="week", target=10_000_000, direction="at_least"))
    await db.commit()
    for _ in range(2):
        await load(shop_frame(), into=shop)
    news = list((await db.execute(select(Insight).where(Insight.kind == "goal"))).scalars())
    assert len(news) == 1 and "is behind its goal for the week" in news[0].narrative


async def test_a_goal_on_a_lost_column_explains_itself(load, shop, db):
    goal = Goal(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id,
                metric="revenue", grain="week", target=5, direction="at_least")
    db.add(goal)
    await db.commit()
    await load(shop_frame().drop("revenue"), into=shop)
    await db.refresh(goal)
    assert goal.progress["status"] == "broken" and "not in the data any more" in goal.progress["note"]


async def test_a_goal_that_is_reached_does_not_wait_for_more_records(load):
    df = pl.DataFrame({
        "order_date": [date(2025 + m // 12, m % 12 + 1, 3) for m in range(20)] * 3,
        "revenue": [100.0 + i for i in range(60)], "region": ["a", "b", "c"] * 20,
    })
    ds = await load(df)
    assert (await _measure(ds, target=1))["status"] == "met"
    over = await _measure(ds, target=1, direction="at_most")
    assert over["status"] == "missed" and "over the limit" in over["note"]


async def test_a_week_that_ends_with_a_free_weekend_is_finished(load):
    """A business that never sells on weekends would otherwise never hear how its week ended."""
    weekdays = shop_frame(extra_days=0).filter(pl.col("order_date").dt.weekday() <= 5)
    p = await _measure(await load(weekdays), grain="week", target=10_000_000)
    assert weekdays["order_date"].max().weekday() == 4
    assert p["days_left"] == 0 and p["status"] == "missed" and p["note"].startswith("Finished at")
    # Every day sells here, so two missing ones may only be late.
    late = shop_frame(extra_days=0).filter(pl.col("order_date") < date(2026, 8, 1))
    assert (await _measure(await load(late), grain="week", target=10_000_000))["days_left"] == 2


async def test_the_day_of_the_load_is_not_a_full_day(load, monkeypatch):
    """Changing a goal the day after the load must not count the morning it was loaded in as a day."""
    today = datetime.now(UTC).date()
    df = shop_frame()
    ds = await load(df.with_columns(pl.col("order_date") + (today - df["order_date"].max())))
    ds.source_type = "postgres"

    class Tomorrow(datetime):
        @classmethod
        def now(cls, tz=None):
            return datetime.now(tz) + timedelta(days=1)

    monkeypatch.setattr(gs, "datetime", Tomorrow)
    assert (await _measure(ds))["as_of"] == (today - timedelta(days=1)).isoformat()


async def test_a_large_goal_is_explained_in_whole_numbers(shop):
    p = await _measure(shop, target=1_000_000)
    p["needed"] = {
        "per_day": 241.4, "recent_per_day": 84.71, "best_per_day": 92.62, "best_start": "2026-07-01", "beyond_best": True,
    }
    note = gs._note(p, "month", 2000, "at_least")
    assert "takes 241 a day" in note and "lately it is 85." in note and "was 93 a day" in note
    # A goal of 99.5 is about small numbers, and so is 1.5 a day.
    p["needed"] = {"per_day": 241.4, "recent_per_day": 84.71}
    assert "84.71" in gs._note(p, "month", 99.5, "at_least")
    p["needed"] = {"per_day": 241.4, "recent_per_day": 1.5}
    assert "1.50" in gs._note(p, "month", 2000, "at_least")
