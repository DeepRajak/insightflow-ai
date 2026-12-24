"""The finding, worked out again under other reasonable choices."""
from __future__ import annotations

import math
import random
from datetime import date, timedelta

import polars as pl
import pytest

from app.services import planted, sample_data
from app.services.investigation.alternatives import explore
from app.services.sample_data import Change
from tests.data.shop import LAST_WEEK, shop_frame
from tests.test_services.test_investigation import prepare, run, status

TODAY = date(2026, 12, 23)


def how(w):
    return w["baseline"], w["records"], w["basis"]


def rows_of(r, way):
    """What the query behind a way returned: period, value, days, records."""
    return next(e for e in r["evidence"] if e["id"] == way["evidence"])["rows"]


async def test_a_real_drop_holds_every_way():
    r = await run(shop_frame())
    ways = r["alternatives"]
    # 3 baselines and 3 sets of records, less the way the finding itself was worked out. Every
    # week has 7 days, so a daily average would be the total again.
    assert ways["total"] == ways["agree"] == len(ways["ways"]) == 8
    assert ways["choices"]["basis"] == {"total": "Total"}
    assert status(r, "choices") == "pass" and r["verdict"] == "solid"
    assert ways["ways"] == sorted(ways["ways"], key=lambda w: w["change_pct"])
    check = next(c for c in r["checks"] if c["id"] == "choices")
    low, high = abs(ways["high_pct"]), abs(ways["low_pct"])
    assert check["detail"] == f"Yes. Worked out 8 other ways, it fell between {low:.1f}% and {high:.1f}%."


async def test_the_finding_itself_is_not_one_of_the_other_ways():
    r = await run(shop_frame())
    found = r["alternatives"]
    assert how(found["main"]) == ("previous", "all", "total") not in [how(w) for w in found["ways"]]
    assert abs(found["main"]["change_pct"] - r["headline"]["change_pct"]) < 1e-9
    known = {e["id"] for e in r["evidence"]}
    assert {w["evidence"] for w in [found["main"], *found["ways"]]} <= known


async def test_the_largest_records_are_left_out_by_rank():
    """A third of this shop's records share the largest amount. Leaving out by size left out none."""
    df = shop_frame()
    r = await run(df)
    found = r["alternatives"]
    every = rows_of(r, found["main"])
    kept = rows_of(r, next(w for w in found["ways"] if w["records"] == "without_largest"))
    gone = [a[3] - b[3] for a, b in zip(every, kept, strict=True)]
    assert sum(gone) == math.ceil(0.01 * sum(row[3] for row in every))
    weeks = df.filter(pl.col("revenue") == 90.0).group_by(pl.col("order_date").dt.truncate("1w")).len()
    equal = dict(weeks.iter_rows())
    # Which of the equal ones go is a free choice, so every week gives up its fair share and no more.
    held = [equal[date.fromisoformat(row[0][:10])] for row in every]
    assert all(abs(g - sum(gone) * n / sum(held)) < 1 for g, n in zip(gone, held, strict=True))
    assert [a[1] - b[1] for a, b in zip(every, kept, strict=True)] == [90 * n for n in gone]


async def test_largest_means_far_from_zero_and_blanks_are_not_counted():
    start = date(2026, 1, 5)
    rows = [(start + timedelta(days=d), "AB"[i % 2], None if i > 7 else 10.0) for d in range(140) for i in range(20)]
    rows.append((start + timedelta(days=135), "A", -5000.0))
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    way = next(w for w in r["alternatives"]["ways"] if w["records"] == "without_largest")
    every, kept = rows_of(r, r["alternatives"]["main"]), rows_of(r, way)
    assert sum(a[3] - b[3] for a, b in zip(every, kept, strict=True)) == math.ceil(0.01 * (9 * 7 * 8 + 1))
    assert way["current"] > 0 > r["alternatives"]["main"]["current"]


@pytest.mark.parametrize("weeks_ago,expected", [(1, {"previous", "mean_4", "median_8"}), (3, {"mean_4", "median_8"}), (6, {"median_8"})])
async def test_a_daily_average_is_another_way_only_when_the_days_differ(weeks_ago, expected):
    gap = LAST_WEEK - timedelta(weeks=weeks_ago) + timedelta(days=2)
    r = await run(shop_frame().filter(pl.col("order_date") != gap))
    ways = r["alternatives"]["ways"]
    assert {w["baseline"] for w in ways if how(w)[1:] == ("all", "per_day")} == expected


async def test_leaving_out_records_from_other_weeks_is_not_another_way():
    """All the largest records are six weeks back, where only the longest comparison looks."""
    start, rng = date(2026, 1, 5), random.Random(1)
    rows = [
        (start + timedelta(days=d), "AB"[i % 2], 1000.0 if d // 7 == 13 and i < 3 else rng.uniform(9, 10))
        for d in range(140) for i in range(20)
    ]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    without = [how(w) for w in r["alternatives"]["ways"] if w["records"] == "without_largest"]
    assert without == [("median_8", "without_largest", "total")]


async def test_ways_that_agree_by_chance_are_still_counted():
    """Every day sold exactly the same, so every way gives 0%. They are different calculations all the same."""
    start = date(2026, 1, 5)
    rows = [(start + timedelta(days=d), "AB"[i % 2], 10.0) for d in range(140) for i in range(4)]
    _, _, inv = await prepare(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    scope, _ = await inv.resolve_scope()
    found = await explore(inv, scope)
    assert len({how(w) for w in found["ways"] if w["records"] == "without_top_day"}) == 3


async def test_a_column_may_have_any_name():
    """The names used inside the queries are common words, and a table may have them too."""
    df = shop_frame().rename({"region": "turn", "product": "period", "quantity": "days", "revenue": "value"})
    r = await run(df, metric="value")
    assert r["alternatives"]["total"] == 8


async def test_a_fall_from_one_spike_is_called_doubtful():
    """Last week was unusually good. Against it this week is down, against anything else it is up."""
    rows, start = [], date(2026, 1, 5)
    for offset in range(20 * 7):
        week = offset // 7
        value = 100.0 + week * 2 + (60 if week == 18 else 0)
        rows += [(start + timedelta(days=offset), region, value) for region in ("A", "B")]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    assert r["headline"]["direction"] == "down"
    assert status(r, "choices") == "warn"
    check = next(c for c in r["checks"] if c["id"] == "choices")
    assert "Not necessarily" in check["detail"] and "week before" in check["detail"]


async def test_a_few_large_records_are_noticed():
    rng = random.Random(3)
    rows, start = [], date(2026, 1, 5)
    for offset in range(20 * 7):
        week = offset // 7
        for _ in range(20):
            rows.append((start + timedelta(days=offset), rng.choice("AB"), 10.0 * (0.9 if week == 19 else 1)))
        if week == 19 and offset % 7 < 3:
            rows.append((start + timedelta(days=offset), "A", 400.0))
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    assert r["headline"]["direction"] == "up"
    without = [w for w in r["alternatives"]["ways"] if w["records"] == "without_largest"]
    assert without and not any(w["agrees"] for w in without)
    assert status(r, "choices") == "warn"


async def test_averages_have_no_daily_version():
    _, profile, inv = await prepare(sample_data.build(TODAY))
    scope, partial = await inv.resolve_scope(metric="discount_pct")
    assert scope.measure.denominator
    r = await inv.investigate(scope, partial)
    assert r["alternatives"]["choices"]["basis"] == {"total": "Total"}
    # What is left out is left out of the count as well, or the average would be too low.
    without = next(w for w in r["alternatives"]["ways"] if how(w) == ("previous", "without_largest", "total"))
    assert 0 < without["current"] < r["alternatives"]["main"]["current"]


# ── A change someone hides ────────────────────────────────────────────


async def test_finds_what_was_hidden_and_stays_quiet_when_nothing_was():
    for change in (Change(), Change("West", None, 0.6), Change(None, "Rain Shell", 0.5)):
        result = await planted.investigate(TODAY, change, seed=4)
        assert planted.outcome(result, change) == "found"
    quiet = [planted.outcome(await planted.investigate(TODAY, None, seed=s), None) for s in range(10)]
    assert quiet.count("quiet") >= 9


async def test_noise_in_another_split_does_not_steal_the_finding():
    """These shops used to be blamed on a sales channel that only wobbles a lot."""
    for seed in (2, 4, 9):
        result = await planted.investigate(TODAY, Change(), seed=seed)
        assert {p["segment"] for p in result["path"]} == {"West", "Trail Pack"}


def test_the_sample_shop_is_unchanged():
    assert sample_data.build(TODAY).equals(sample_data.build(TODAY, change=Change("West", "Trail Pack", 0.12), seed=20))


async def test_a_rise_from_nothing_is_not_confirmed_by_ways_that_fall():
    """No sales last week, a few this week. That is up on last week and far down on every longer stretch."""
    start = date(2026, 1, 5)
    rows = [
        (start + timedelta(days=offset), region, 5.0 if offset // 7 == 19 else 100.0)
        for offset in range(20 * 7) if offset // 7 != 18 for region in ("A", "B")
    ]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"))
    assert r["headline"]["direction"] == "up" and r["headline"]["change_pct"] is None
    assert r["alternatives"]["agree"] == 0 and status(r, "choices") == "warn"
