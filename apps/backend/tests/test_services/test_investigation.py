"""Investigations are tested on data where the right answer was planted."""
from __future__ import annotations

import random
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from app.services import eda_service, etl_service, query_service
from app.services.cleaning_service import clean_dataframe
from app.services.insights_service import detect, investigator_for
from app.services.investigation import story as story_writer
from app.services.investigation.engine import (
    CannotInvestigate,
    Investigator,
    checks_that_can_lower,
    whole_periods,
)
from app.services.investigation.story import plain_story, review, write_story
from app.services.profile import Measure, build_profile
from tests.data.shop import LAST_WEEK, shop_frame


async def prepare(df: pl.DataFrame):
    df, report = clean_dataframe(df)
    ds = SimpleNamespace(
        id=uuid.uuid4(), eda_report=eda_service.compute_eda(df), schema_info=etl_service.infer_schema(df),
        row_count=len(df), cleaning_report=report,
    )
    await query_service.prime(ds, df)
    profile = build_profile(ds)
    return ds, profile, investigator_for(ds, profile)


async def run(df: pl.DataFrame, **scope):
    _, _, inv = await prepare(df)
    resolved, partial = await inv.resolve_scope(**scope)
    return await inv.investigate(resolved, partial)


def status(result, key):
    return next(c["status"] for c in result["checks"] if c["id"] == key)


async def test_finds_the_planted_cause():
    r = await run(shop_frame())
    assert r["scope"]["current"]["start"] == LAST_WEEK.isoformat()  # the unfinished week is skipped
    assert r["headline"]["direction"] == "down"
    assert [p["segment"] for p in r["path"]] == ["West", "Gadget Pro"]
    assert r["path"][1]["share"] > 90
    assert r["verdict"] == "solid"


async def test_no_change_planted_means_no_strong_claim():
    r = await run(shop_frame(planted=False))
    assert r["verdict"] == "noise"
    assert "ordinary variation" in plain_story(r)["headline"]


async def test_contributions_add_up_exactly():
    r = await run(shop_frame())
    for split in r["drivers"]:
        total = sum(s["contribution"] for s in split["segments"]) + split["other"]
        assert total == pytest.approx(r["headline"]["change"])
    c = r["components"]
    assert c["volume_effect"] + c["value_effect"] == pytest.approx(r["headline"]["change"])


async def test_every_evidence_query_runs_as_shown():
    ds, _, inv = await prepare(shop_frame())
    scope, partial = await inv.resolve_scope()
    r = await inv.investigate(scope, partial)
    ids = [e["id"] for e in r["evidence"]]
    assert len(ids) == len(set(ids))
    for e in r["evidence"]:
        again = (await query_service.run_untrusted_sql(ds, e["sql"])).rows
        if e["title"].endswith(f"(first {len(e['rows'])} of {len(again)} rows)"):
            again = again[:len(e["rows"])]
        assert sorted(map(str, again)) == sorted(map(str, e["rows"]))
    referenced = [r["headline"]["evidence"], *[d["evidence"] for d in r["drivers"] + r["drill"]]]
    assert set(referenced) <= set(ids)


async def test_change_in_an_average_splits_into_rate_and_mix():
    """Prices do not move, but cheap items take over. The average falls because of mix alone."""
    rows = []
    for i in range(20):
        day = date(2026, 1, 1) + timedelta(days=i)
        cheap = 2 if i < 19 else 8
        rows += [(day, "cheap", 10.0)] * cheap + [(day, "dear", 100.0)] * (10 - cheap)
    df = pl.DataFrame(rows, schema=["date", "tier", "price"], orient="row")
    r = await run(df, metric="price", grain="day")
    split = r["drivers"][0]
    assert sum(s["contribution"] for s in split["segments"]) == pytest.approx(r["headline"]["change"])
    assert sum(abs(s["rate_effect"]) for s in split["segments"]) == pytest.approx(0)


async def test_single_huge_record_is_called_out():
    rng = random.Random(3)
    rows = [
        (date(2026, 1, 1) + timedelta(days=d), rng.choice(["a", "b"]), 100.0 + rng.random())
        for d in range(84) for _ in range(5)
    ]
    rows.append((date(2026, 3, 24), "a", 50_000.0))
    r = await run(pl.DataFrame(rows, schema=["date", "team", "amount"], orient="row"), period=date(2026, 3, 24))
    assert status(r, "single") == "warn"
    assert r["verdict"] == "caution"


async def test_missing_days_are_called_out():
    df = shop_frame(planted=False, extra_days=0)
    gap = [LAST_WEEK + timedelta(days=i) for i in (1, 2, 3)]
    r = await run(df.filter(~pl.col("order_date").is_in(gap)))
    assert status(r, "coverage") == "warn"
    assert r["verdict"] == "caution"


async def test_names_with_quotes_are_safe():
    df = shop_frame().with_columns(
        pl.col("region").replace("West", "O'Hare \"West\"; DROP TABLE data; --")
    )
    r = await run(df)
    assert r["path"][0]["segment"].startswith("O'Hare")
    assert r["path"][1]["segment"] == "Gadget Pro"


@pytest.mark.parametrize("df,message", [
    (pl.DataFrame({"region": ["a", "b", "a"], "sales": [1, 2, 3]}), "no date column"),
    (pl.DataFrame({"date": [date(2026, 1, 1), date(2026, 1, 1)], "sales": [1, 2]}), "no date column"),
])
async def test_says_why_it_cannot_help(df, message):
    _, _, inv = await prepare(df)
    with pytest.raises(CannotInvestigate, match=message):
        await inv.resolve_scope()


async def test_unknown_measure_lists_the_real_ones():
    _, _, inv = await prepare(shop_frame())
    with pytest.raises(CannotInvestigate, match="Available: Revenue"):
        await inv.resolve_scope(metric="profit")


async def test_distinct_counts_are_never_added_up():
    df = shop_frame().with_columns((pl.int_range(pl.len()) % 40).cast(pl.Utf8).alias("customer"))
    _, profile, inv = await prepare(df)
    profile.measures.insert(0, Measure("customers", "Customers", "distinct", 'COUNT(DISTINCT "customer")'))
    scope, partial = await inv.resolve_scope()
    r = await inv.investigate(scope, partial)
    assert r["path"] == []


async def test_plain_story_passes_its_own_checks():
    for planted in (True, False):
        r = await run(shop_frame(planted=planted))
        assert review(plain_story(r), r) == []


async def test_review_rejects_invented_figures_and_causes():
    r = await run(shop_frame())
    draft = {
        "headline": "Revenue fell 41% in the West",
        "paragraphs": [{"text": "The drop was caused by a stockout.", "evidence": []}],
    }
    problems = " ".join(review(draft, r))
    assert "41%" in problems and "claims a cause" in problems


def with_followup(r):
    r["evidence"].append({
        "id": "F1", "title": "Which days?", "sql": "SELECT 1", "columns": ["day", "units"],
        "rows": [["Monday", 137], ["Tuesday", 142]], "followup": True,
    })
    return r


async def test_model_may_add_but_not_rewrite(fake_ai):
    r = with_followup(await run(shop_frame()))
    fake_ai.replies = [{
        "findings": [{"text": "It sold 137 on Monday.", "evidence": ["F1", "F9"]}],
        "next_steps": ["Ask the West warehouse about stock."],
    }]
    story, plain = await write_story(r, None), plain_story(r)
    assert story["headline"] == plain["headline"]
    assert story["paragraphs"][-2] == {"text": "It sold 137 on Monday.", "source": "ai", "evidence": ["F1"]}
    assert [p for p in story["paragraphs"] if "source" not in p] == plain["paragraphs"]


async def test_bad_additions_are_dropped(fake_ai):
    r = with_followup(await run(shop_frame()))
    bad = {"findings": [{"text": "It sold 555 due to rain.", "evidence": ["F1"]}], "next_steps": []}
    fake_ai.replies = [bad, bad]
    story = await write_story(r, None)
    assert story["paragraphs"] == plain_story(r)["paragraphs"] and story["rejected_draft"]
    assert "REJECTED" in fake_ai.requests[1].user_prompt


async def test_a_collapse_hidden_by_the_total_is_still_found():
    """Noise in the rest of the shop swamps the total, but the segment itself is unmistakable."""
    rng = random.Random(9)
    rows = []
    for week in range(30):
        big = rng.gauss(100_000, 9_000)
        small = 500.0 if week == 29 else rng.gauss(9_000, 250)
        day = date(2026, 1, 5) + timedelta(weeks=week)
        rows += [(day + timedelta(days=i), "Main", big / 7) for i in range(7)]
        rows += [(day + timedelta(days=i), "Outlet", small / 7) for i in range(7)]
    _, _, inv = await prepare(pl.DataFrame(rows, schema=["date", "store", "sales"], orient="row"))
    scope, _ = await inv.resolve_scope(grain="week")
    found = await inv.locate(scope, (await inv.headline(scope))["change"], await inv.series(scope))
    assert [p["segment"] for p in found["path"]] == ["Outlet"] and found["place"]["distance"] > 5
    result = await inv.investigate(scope, False)
    story = plain_story(result)
    assert story["headline"].startswith("Sales in Outlet fell 9") and story["headline"].endswith("The total hides it.")
    assert not story_writer.review(story, result)


class TestDetect:
    steady = [100, 102, 99, 101, 100, 103, 98, 101]

    def test_quiet_series(self):
        assert detect(self.steady) is None

    def test_drop(self):
        found = detect([*self.steady, 60])
        assert found["kind"] == "anomaly" and found["severity"] == "critical"

    def test_return_to_normal_is_not_an_alarm(self):
        assert detect([*self.steady, 60, 101])["kind"] == "recovery"

    def test_steady_growth_is_a_trend_not_an_anomaly(self):
        assert detect([100, 104, 108, 112, 117, 122, 127, 132])["kind"] == "trend"

    def test_short_history_stays_silent(self):
        assert detect([1, 100, 1, 100]) is None


def references(value):
    if isinstance(value, dict):
        for k, v in value.items():
            if k in ("evidence",) and isinstance(v, str):
                yield v
            else:
                yield from references(v)
    elif isinstance(value, list):
        for v in value:
            yield from references(v)


async def test_evidence_is_numbered_without_gaps_and_every_reference_resolves():
    r = await run(shop_frame())
    ids = [e["id"] for e in r["evidence"]]
    assert ids == [f"E{i}" for i in range(1, len(ids) + 1)]
    assert r["headline"]["evidence"] == "E1"
    assert "product" in next(e for e in r["evidence"] if e["id"] == r["drill"][0]["evidence"])["sql"]
    rests_on = set(references({k: v for k, v in r.items() if k != "evidence"}))
    used = [e["id"] for e in r["evidence"] if e["used"]]
    assert rests_on == set(used) and used == ids[:len(used)]


@pytest.mark.parametrize("planted", [True, False])
async def test_every_query_that_runs_is_on_record(planted):
    """More ways to split than are opened, one with a single value and one with far too many."""
    df = shop_frame(planted=planted).with_columns(
        channel=pl.format("Channel {}", pl.int_range(pl.len()) % 3),
        town=pl.format("Town {}", pl.int_range(pl.len()) % 45),
    )
    _, profile, inv = await prepare(df)
    profile.dimensions += ["order_id"]
    ran, run_sql = [], inv._run_sql

    async def counted(sql):
        ran.append(sql)
        return await run_sql(sql)

    inv._run_sql = counted
    r = await inv.investigate(*await inv.resolve_scope())
    assert sorted(ran) == sorted(e["sql"] for e in r["evidence"])
    left = [e for e in r["evidence"] if not e["used"]]
    assert any("order_id" in e["sql"] for e in left)
    assert all(len(e["rows"]) <= 10 for e in left)
    many = next(e for e in left if e["title"].startswith("Revenue by order id"))
    assert many["title"] == "Revenue by order id (first 10 of 201 rows)"


async def test_the_query_that_picks_the_place_is_part_of_the_write_up():
    r = await run(shop_frame())
    choice = next(e for e in r["evidence"] if e["id"] == r["place"]["evidence"])
    assert choice["used"] and choice["title"].startswith("Every place against its own earlier weeks")
    assert r["place"]["segment"] == " / ".join(p["segment"] for p in r["path"])


def by_week(amounts: dict[str, list[float]], start=date(2026, 1, 5)) -> pl.DataFrame:
    """Seven equal days for each weekly amount of each region."""
    return pl.DataFrame(
        [(start + timedelta(days=7 * w + d), name, v / 7) for name, weeks in amounts.items()
         for w, v in enumerate(weeks) for d in range(7) if v],
        schema=["date", "region", "sales"], orient="row",
    )


def wobble(size: float, weeks: int = 20, seed: int = 4) -> list[float]:
    rng = random.Random(seed)
    return [size * (1 + rng.uniform(-0.02, 0.02)) for _ in range(weeks)]


async def test_a_region_that_is_nearly_everything_is_named():
    """India is 90% of sales and fell by a third. That is India, and not "spread out"."""
    r = await run(by_week({"India": [*wobble(9000), 6000], "UK": [*wobble(600, seed=5), 600], "US": [*wobble(400, seed=6), 400]}), grain="week")
    assert [p["segment"] for p in r["path"]] == ["India"]


async def test_a_fall_everywhere_names_nobody():
    r = await run(by_week({n: [*wobble(1000, seed=i), 700] for i, n in enumerate("ABCD")}), grain="week")
    assert r["path"] == [] and status(r, "variation") == "pass"
    assert r["verdict"] == "caution"  # with no year to compare, it can be a holiday


async def test_a_segment_that_goes_against_the_total_is_told_as_its_own_story():
    r = await run(by_week({"A": [*wobble(1000), 100], "B": [*wobble(5000, seed=5), 6100]}), grain="week")
    story = plain_story(r)
    assert not story_writer.review(story, r)
    assert all(s["segment"] in story["headline"] for s in r["path"][:1])


async def test_several_that_stopped_are_the_news():
    """Nine stations closed in Chicago, and the first version led with the one their passengers went to."""
    shops = {f"Shop {i}": [*wobble(1000, seed=i), 1000] for i in range(6)} | {n: [*wobble(900, seed=9), 0] for n in ("North", "Pier", "Quay")}
    shops["Shop 0"][-1] = 1600
    r = await run(by_week(shops), grain="week")
    story = plain_story(r)
    assert story["headline"].startswith("Sales fell to zero in") and "Pier" in story["paragraphs"][1]["text"]
    assert not story_writer.review(story, r)


async def test_an_older_period_has_its_history():
    """The chart used to hold the newest 60 periods only, so an old one seemed to have none before it."""
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(300)]
    rows = [(d, r, 40.0 if d == date(2025, 3, 20) else 100.0 + d.day % 3) for d in days for r in "AB"]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"), grain="day", period=date(2025, 3, 20))
    assert status(r, "variation") == "pass"


async def test_a_shorter_month_is_not_a_fall():
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(365 + 31 + 28)]
    df = pl.DataFrame([(d, r, 100.0 + (d.day * 7 + ord(r)) % 5) for d in days for r in "AB"], schema=["date", "region", "sales"], orient="row")
    r = await run(df, grain="month", period=date(2026, 2, 1))
    assert r["headline"]["change_pct"] < -9 and r["path"] == [] and r["verdict"] != "solid"
    assert status(r, "length") == "warn" and status(r, "variation") == "warn"


async def test_a_region_whose_last_days_did_not_arrive_is_called_out():
    """Every day has records, from the others. Only the total of the West is short."""
    df = by_week({"West": wobble(3000, 21), "East": wobble(4000, 21, seed=5)})
    last = date(2026, 1, 5) + timedelta(weeks=20)
    df = df.filter(~((pl.col("region") == "West") & (pl.col("date") >= last + timedelta(days=3))))
    r = await run(df, grain="week", period=last)
    assert r["path"][0]["segment"] == "West" and status(r, "arrived") == "warn" and r["verdict"] != "solid"


async def test_a_new_name_is_not_a_loss():
    r = await run(by_week({"West": [*wobble(3000), 0], "Western": [0] * 20 + [3010], "East": [*wobble(4000, seed=5), 4000]}), grain="week")
    assert status(r, "renamed") == "warn" and r["verdict"] != "solid"


async def test_a_shop_that_closes_on_sundays():
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(60)]
    days = days[:next(i for i in range(50, 60) if days[i].weekday() == 6) + 1]
    rows = [(d, r, 5.0 if d.weekday() == 6 else 100.0) for d in days for r in "AB"]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"), grain="day", period=days[-1])
    assert status(r, "weekday") == "warn" and r["verdict"] != "solid"


async def test_a_change_of_mix_is_not_blamed_on_a_segment():
    """Each region charges what it always did. There are only more orders from the cheap one."""
    rows = [
        (date(2026, 1, 5) + timedelta(days=i), r, p)
        for i in range(70) for r, p, n in (("Cheap", 10.0, 4 if i < 63 else 20), ("Dear", 90.0, 10)) for _ in range(n)
    ]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "price"], orient="row"), grain="week", metric="price")
    story = plain_story(r)
    assert "mostly from a change of mix in region" in story["headline"]
    assert not story_writer.review(story, r)


async def test_one_huge_order_is_not_a_change_in_a_region():
    df = by_week({"A": wobble(1000, 21), "B": wobble(5000, 21, seed=5)})
    last = date(2026, 1, 5) + timedelta(weeks=20, days=2)
    r = await run(pl.concat([df, pl.DataFrame([(last, "A", 900.0)], schema=df.schema, orient="row")]), grain="week", period=last)
    story = plain_story(r)
    assert r["path"] == [] and r["searched"]["one_record"]["segment"] == "A"
    assert any("except A, and there one record of 900 on 27 May 2026" in p["text"] for p in story["paragraphs"])
    assert not story_writer.review(story, r)


async def test_amounts_in_two_currencies_are_not_one_total():
    frame = by_week({"A": wobble(1000, 12), "B": wobble(900, 12)}).with_columns(
        sales=pl.when(pl.col("region") == "A").then(pl.lit("$")).otherwise(pl.lit("€")) + pl.col("sales").round(2).cast(pl.Utf8)
    )
    clean, report = clean_dataframe(frame)
    assert report["mixed_currency"] == {"sales": ["$", "€"]} and not report["currency"]
    assert any("adds different currencies together" in w for w in report["warnings"])


async def test_the_check_on_normal_movement_shows_where_its_expected_value_comes_from():
    r = await run(shop_frame())
    variation = next(c for c in r["checks"] if c["id"] == "variation")
    source = next(e for e in r["evidence"] if e["id"] == variation["evidence"])
    shown = {row[0][:10]: row[1] for row in source["rows"]}
    assert shown == {p["period"]: p["value"] for p in r["series"]}
    finished = next(c for c in r["checks"] if c["id"] == "complete")
    source = next(e for e in r["evidence"] if e["id"] == finished["evidence"])
    assert source["columns"] == ["first_day", "last_day", "usual_gap"]


# ── What the checks can and cannot do ─────────────────────────────────


async def test_a_question_nobody_can_answer_is_shown_and_does_not_count():
    r = await run(shop_frame())  # 30 weeks and two days, from January
    season = next(c for c in r["checks"] if c["id"] == "season")
    assert season["title"] == "Does this happen every July?" and season["status"] == "note"
    assert season["detail"] == "Cannot say. The data covers 30 weeks."
    assert r["verdict"] == "solid"


async def test_it_says_how_many_checks_can_lower_the_grade():
    """The period was picked by the engine, which only takes a whole one, so that check had nothing to fail."""
    r = await run(shop_frame())
    can = {c["id"] for c in r["checks"] if c["can_lower"]}
    assert can == {"variation", "coverage", "single", "blanks", "choices"}
    assert r["checks_that_can_lower"] == 5
    last = plain_story(r)["paragraphs"][-1]["text"]
    assert last == "Five checks could have lowered its grade. None did."
    r = await run(shop_frame(), period=LAST_WEEK)
    assert r["checks_that_can_lower"] == 6
    r["checks"] = [c for c in r["checks"] if c["id"] in ("segment", "coverage", "season")]
    assert plain_story(r)["paragraphs"][-1]["text"] == "One check could have lowered its grade. It did not."
    r["checks"] = [c for c in r["checks"] if c["id"] != "coverage"]
    assert plain_story(r)["paragraphs"][-1]["text"] == "No check that could lower its grade was possible on this data."


def test_a_check_from_elsewhere_counts_when_it_passed_or_warned():
    rows = [{"status": "pass"}, {"status": "warn"}, {"status": "note"}, {"status": "unknown"}, {"status": "pass", "can_lower": False}]
    assert checks_that_can_lower(rows) == 2


async def test_when_the_total_is_ordinary_the_grade_hangs_on_the_segment():
    rng = random.Random(9)
    rows = []
    for week in range(30):
        day = date(2026, 1, 5) + timedelta(weeks=week)
        big, small = rng.gauss(100_000, 5_000), 500.0 if week == 29 else rng.gauss(9_000, 250)
        rows += [(day + timedelta(days=i), "Main", big / 7) for i in range(7)]
        rows += [(day + timedelta(days=i), "Outlet", small / 7) for i in range(7)]
    r = await run(pl.DataFrame(rows, schema=["date", "store", "sales"], orient="row"), grain="week")
    assert (status(r, "variation"), status(r, "segment")) == ("note", "pass")
    can = {c["id"]: c["can_lower"] for c in r["checks"]}
    assert can["segment"] and not can["variation"]


async def test_too_little_history_is_said_beside_the_stamp():
    start = date(2026, 1, 5)
    rows = [
        (start + timedelta(days=d), region, 100.0 - 40 * (d >= 21) * (region == "A"))
        for d in range(28) for region in "ABC" for _ in range(3)
    ]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"), grain="week")
    text = plain_story(r)["paragraphs"][-1]["text"]
    assert text.endswith("Is this just normal movement? Not enough history to say. Only 3 earlier weeks to compare.")
    assert text.startswith("Read this with care.") and r["verdict"] == "caution"


def two_years(january):
    """Two years by the day. The step into each January is what `january` says, by year."""
    days = [date(2025, 1, 1) + timedelta(days=i) for i in range(365 + 31)]
    return pl.DataFrame(
        [(d, r, 100.0 * (january[d.year] if d.month == 1 else 1)) for d in days for r in "AB"],
        schema=["date", "region", "sales"], orient="row",
    )


@pytest.mark.parametrize("last_year,expected", [(0.6, "warn"), (1.0, "pass")])
async def test_the_same_step_a_year_earlier_has_a_receipt(last_year, expected):
    df = two_years({2025: 1.0, 2026: 0.6})
    before = pl.DataFrame(
        [(date(2024, 12, d), r, 100.0) for d in range(1, 32) for r in "AB"], schema=df.schema, orient="row",
    )
    df = df.with_columns(sales=pl.when(pl.col("date") < date(2025, 2, 1)).then(100.0 * last_year).otherwise(pl.col("sales")))
    r = await run(pl.concat([before, df]), grain="month")
    season = next(c for c in r["checks"] if c["id"] == "season")
    assert season["title"] == "Does this happen every January?" and season["status"] == expected
    assert next(e for e in r["evidence"] if e["id"] == season["evidence"])["title"] == "Sales: January 2025 against December 2024"


async def test_a_day_with_years_of_data_before_it_can_be_compared():
    """The chart holds 60 days, and a year earlier lies far outside it."""
    days = [date(2024, 1, 1) + timedelta(days=i) for i in range(800)]
    rows = [(d, r, 40.0 if d == days[-1] else 100.0) for d in days for r in "AB"]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"), grain="day")
    assert status(r, "season") == "pass"


async def test_an_early_period_is_not_said_to_lack_data():
    """Two years of data, and a month close to its start. The reason is where the data starts, not how long it is."""
    r = await run(two_years({2025: 0.5, 2026: 1.0}), grain="month", period=date(2025, 2, 1))
    season = next(c for c in r["checks"] if c["id"] == "season")
    assert (season["status"], season["detail"]) == ("note", "Cannot say. The data only starts on 1 Jan 2025.")


@pytest.mark.parametrize("first,last,grain,size", [
    (date(2026, 1, 1), date(2026, 7, 31), "month", 7), (date(2026, 1, 15), date(2026, 3, 14), "month", 2),
    (date(2026, 1, 15), date(2026, 3, 13), "month", 1), (date(2026, 1, 5), date(2026, 1, 18), "week", 2),
    (date(2026, 1, 5), date(2026, 1, 5), "day", 1),
])
def test_how_long_the_data_is(first, last, grain, size):
    assert whole_periods(first, last, grain) == size


async def test_an_unfinished_period_is_marked_in_the_series():
    r = await run(shop_frame())
    assert [bool(p.get("unfinished")) for p in r["series"]] == [False] * (len(r["series"]) - 1) + [True]


@pytest.mark.parametrize("today", [date(2026, 12, 23), date(2027, 3, 1), date(2027, 7, 11)])
async def test_the_sample_shop_always_gives_a_newcomer_a_real_finding(today):
    """The first thing a new user sees, whatever weekday they arrive on."""
    from app.services import sample_data

    r = await run(sample_data.build(today))
    assert r["verdict"] == "solid"
    assert [p["segment"] for p in r["path"]] == ["West", "Trail Pack"]


async def test_the_same_amounts_in_another_order_are_no_change():
    """0.1 + 0.2 + 0.3 and 0.3 + 0.2 + 0.1 differ in the last digit, and that is not a fall in revenue."""
    amounts = [0.1, 0.2, 0.3]
    rows = [
        (date(2026, month, day + 1), "ABC"[amounts.index(v)], v)
        for month in range(1, 7) for day, v in enumerate(amounts if month < 6 else amounts[::-1])
    ]
    r = await run(pl.DataFrame(rows, schema=["date", "plan", "revenue"], orient="row"), grain="month", period=date(2026, 6, 1))
    assert (r["verdict"], r["headline"]["direction"], r["headline"]["change"]) == ("flat", "flat", 0)


async def test_a_rise_from_nothing_is_not_called_unlike_last_year():
    """The shop closes every January. This year it sold nothing at all, last year a little."""
    rows = []
    for year in (2025, 2026):
        for month in range(1, 13 if year == 2025 else 3):
            value = 100.0 if month != 1 else 10.0 if year == 2025 else 0.0
            rows += [(date(year, month, day), "AB"[day % 2], value) for day in range(1, 29)]
    r = await run(pl.DataFrame(rows, schema=["date", "region", "sales"], orient="row"), grain="month", period=date(2026, 2, 1))
    assert r["headline"]["change_pct"] is None
    assert not [c for c in r["checks"] if c["id"] == "season" and c["status"] == "pass"]


async def test_a_part_larger_than_the_whole_is_not_nearly_all_of_it():
    r = await run(shop_frame())
    title = plain_story(r)["headline"].split(" in the week")[0]
    for share, end in (
        (96.9, ", mostly in West / Gadget Pro"), (97, ", nearly all of it in West / Gadget Pro"),
        (100.5, ", nearly all of it in West / Gadget Pro"), (100.6, ". West / Gadget Pro fell by more than the total."),
        (300, ". West / Gadget Pro fell by more than the total."),
    ):
        r["path"][-1]["share"] = share
        assert plain_story(r)["headline"] == f"{title} in {r['scope']['current']['phrase']}{end}"
    r["path"][0]["share"] = 107.0
    assert "West fell by more than the total did" in plain_story(r)["paragraphs"][1]["text"]
    r["scope"]["kind"] = "ratio"  # its part in an average is not how far it moved itself
    assert plain_story(r)["headline"].endswith(". West / Gadget Pro moved it by more than the whole change.")


def test_the_day_a_source_was_loaded_is_not_a_full_day():
    """Loaded yesterday at ten in the morning, looked at today: yesterday is still half a day."""
    today = datetime.now(UTC).date()
    yesterday = today - timedelta(days=1)
    loaded = datetime.now(UTC) - timedelta(days=1)
    source, file = Investigator(None, None, live=True), Investigator(None, None)
    assert source._finished(yesterday, today, 1)
    source.loaded = file.loaded = loaded
    assert not source._finished(yesterday, today, 1)
    assert file._finished(yesterday, today, 1)  # a file is as it is


# What a real model wrote about a weekly finding: one Tuesday against one Monday.
ONE_DAY = "In West Trail Pack, revenue on 2026-12-15 was 129.0 against 503.1 on 2026-12-07."


@pytest.mark.parametrize("grain,text,noise", [
    ("week", ONE_DAY, True),
    ("week", "It sold 129 on 15 Dec 2026, against 503 on 7 Dec 2026.", True),
    ("week", "It sold 129 on December 15, down from 503 the day before.", True),
    ("week", "On Tuesday it sold 12 units, against 30 a week earlier.", True),
    ("week", "From 14 Dec 2026 to 16 Dec 2026 it sold 129, against 503 before.", True),
    ("week", "It sold 137 on Monday.", False),
    ("week", "It sold 129 in the week of 14 Dec 2026, against 503 in the week of 7 Dec 2026.", False),
    ("week", "From 2026-12-14 to 2026-12-20 it sold 129, against 503 the week before.", False),
    ("week", "Orders fell from 503 to 129, and nothing was sold after 15 Dec 2026.", False),
    ("week", "Sales declined 12 units against the week before.", False),
    ("month", "It sold 129 in the week of 14 Dec 2026, against 503 in the week of 7 Dec 2026.", True),
    ("month", "It sold 129 in the last week, against 503 the week before.", True),
    ("month", "It sold 129 in December 2026, against 503 in November 2026.", False),
    ("day", ONE_DAY, False),
])
def test_what_compares_less_than_the_finding_does(grain, text, noise):
    assert story_writer._compares_less(grain, text) is noise


async def test_added_sentences_compare_whole_periods_in_the_style_of_the_site(fake_ai):
    r = await run(shop_frame())
    r["evidence"].append({
        "id": "F1", "title": "By day", "sql": "SELECT 1", "columns": ["day", "revenue", "size"], "followup": True,
        "rows": [["2026-12-15", 129.0, "Pack 1.50"], ["2026-12-07", 503.1, "Pack 1.50"], ["2026-12-08", 0.0, "Pack 1.50"], ["2026-12-09", None, None]],
    })
    fake_ai.replies = [{
        "findings": [
            {"text": ONE_DAY, "evidence": ["F1"]},
            {"text": "Pack 1.50 fell from 503.1 to 0.0, and nothing came in after 2026-12-15.", "evidence": ["F1"]},
        ],
        "next_steps": ["Ask the West about stock on 2026-12-15."],
    }]
    story = await write_story(r, None)
    assert [p["text"] for p in story["paragraphs"] if p.get("source") == "ai"] == [
        "Pack 1.50 fell from 503.10 to 0, and nothing came in after 15 Dec 2026.",
    ]
    assert story["next_steps"] == ["Ask the West about stock on 15 Dec 2026."]
    assert len(fake_ai.requests) == 1  # it is left out, not asked for again


def about(r, *rows, columns):
    """The same finding with one further query, F1."""
    r["evidence"] = [e for e in r["evidence"] if not e.get("followup")]
    r["evidence"].append({"id": "F1", "title": "?", "sql": "SELECT 1", "columns": columns, "rows": [list(row) for row in rows], "followup": True})
    return r


async def test_an_added_figure_must_belong_to_the_name_beside_it():
    r = await run(shop_frame())
    now, before = (r["scope"][k]["start"] for k in ("current", "baseline"))
    week = r["scope"]["current"]["phrase"]
    by_product = {"columns": ["product", "customers_now", "customers_before"]}
    wide = (("Gadget Pro", 41, 118), ("Cable", 60, 55))
    by_week = {"columns": ["week", "customers"]}
    weeks = ((now, 41), (before, 118))
    long = (("Gadget Pro", now, 41), ("Gadget Pro", before, 118), ("Cable", now, 60), ("Cable", before, 55))

    def wrong(text, rows, columns):
        return story_writer.misplaced({"text": text, "evidence": ["F1"]}, about(r, *rows, columns=columns))

    right = [
        (f"In the West, Gadget Pro went to 41 customers in {week}, against 118 in the week before.", wide, by_product),
        (f"In the West, Gadget Pro went to 41 customers in {week}, against 118 in the week before.", weeks, by_week),
        (f"In the West, Gadget Pro went to 41 customers in {week}, against 118 the week before.", long, {"columns": ["product", "week", "customers"]}),
        ("Gadget Pro fell to 41 customers from 118, while Cable rose to 60 from 55.", wide, by_product),
        ("Gadget Pro had 41 customers, against 118 the week before, and Cable had 60 against 55.", long, {"columns": ["product", "week", "customers"]}),
        ("Gadget Pro lost 77 customers, or 65%.", wide, by_product),
    ]
    for text, rows, columns in right:
        assert wrong(text, rows, **columns) == [], text
    swapped = [
        (f"In the West, Gadget Pro went to 118 customers in {week}, against 41 in the week before.", weeks, by_week),
        ("Gadget Pro fell to 60 customers from 55, while Cable rose to 41 from 118.", wide, by_product),
        ("Cable went to 41 customers, against 118 the week before.", wide, by_product),
        ("Gadget Pro had 60 customers and Cable had 41.", long, {"columns": ["product", "week", "customers"]}),
    ]
    for text, rows, columns in swapped:
        problems = wrong(text, rows, **columns)
        assert problems and all("does not belong to the name beside it" in p for p in problems), text
    assert wrong("Gadget Pro went to 777 customers.", wide, **by_product) == ["777 is not in the evidence"]


async def test_an_added_sentence_may_repeat_the_finding_beside_the_right_name():
    r = about(await run(shop_frame()), ("Web", 5), columns=["channel", "orders"])

    def wrong(text):
        return story_writer.misplaced({"text": text, "evidence": ["F1"]}, r)

    region, product = r["drivers"][0]["segments"], r["drill"][0]["segments"]
    west, other = region[0], next(s for s in region if s["segment"] != "West" and abs(s["current"] - region[0]["current"]) > 1)
    gadget = next(s for s in product if s["segment"] == "Gadget Pro")
    head = r["headline"]
    assert wrong(f"The West made {west['current']:,.0f}, against {west['baseline']:,.0f} before.") == []
    assert wrong(f"Gadget Pro went from {gadget['baseline']:,.0f} to {gadget['current']:,.0f}.") == []
    assert wrong(f"Revenue went from {head['baseline']:,.0f} to {head['current']:,.0f}, with the West behind it.") == []
    assert wrong(f"The West fell {abs(west['change']):,.0f} and the total fell {abs(head['change_pct']):.1f}%.") == []
    assert wrong(f"The West made {other['current']:,.0f}, against {west['baseline']:,.0f} before.")
    assert wrong(f"The West made {head['current']:,.0f}.")


async def test_a_swapped_sentence_is_not_published(fake_ai):
    r = about(await run(shop_frame()), ("Monday", 137), ("Tuesday", 142), columns=["day", "units"])
    bad = {"findings": [{"text": "It sold 142 on Monday.", "evidence": ["F1"]}], "next_steps": []}
    good = {"findings": [{"text": "It sold 137 on Monday.", "evidence": ["F1"]}], "next_steps": []}
    fake_ai.replies = [bad, good]
    story = await write_story(r, None)
    assert "142 does not belong to the name beside it" in fake_ai.requests[1].user_prompt
    assert [p["text"] for p in story["paragraphs"] if p.get("source") == "ai"] == ["It sold 137 on Monday."]


async def test_a_further_query_nobody_quotes_is_marked_as_not_used(fake_ai):
    r = with_followup(await run(shop_frame()))
    r["evidence"].append({**r["evidence"][-1], "id": "F2"})
    fake_ai.replies = [{"findings": [{"text": "It sold 137 on Monday.", "evidence": ["F1"]}], "next_steps": []}]
    await write_story(r, None)
    assert [e["used"] for e in r["evidence"] if e.get("followup")] == [True, False]


@pytest.mark.parametrize(("label", "verb"), [
    ("Revenue", "was"), ("Rides", "were"), ("Total sales", "were"), ("Average rides", "was"), ("Gross", "was"),
])
def test_the_verb_fits_the_measure(label, verb):
    assert story_writer.were(label) == verb
