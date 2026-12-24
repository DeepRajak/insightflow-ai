"""Half a month is never compared with a whole one, and "last month" is said as a date."""
from __future__ import annotations

from datetime import date, timedelta

import polars as pl
import pytest
import pytest_asyncio

from app.services.ai import periods, prompts
from app.services.ai.service import run_ai_query

FIRST, LAST = date(2026, 5, 11), date(2026, 12, 23)
MONTHLY = (
    "SELECT date_trunc('month', order_date) AS month, region, SUM(revenue) AS revenue FROM data GROUP BY 1, 2 ORDER BY 1, 2"
)
LATEST = "(SELECT MAX(order_date) FROM data)"
THIS_MONTH = f"date_trunc('month', {LATEST})"


@pytest_asyncio.fixture
async def orders(load):
    """One sale of 100 a day in the West and 90 in the East, from 11 May to 23 December 2026."""
    days = [FIRST + timedelta(days=i) for i in range((LAST - FIRST).days + 1)]
    rows = [(d, r, f"{r}-{d}", v) for d in days for r, v in (("West", 100.0), ("East", 90.0))]
    return await load(pl.DataFrame(rows, schema=["order_date", "region", "order_id", "revenue"], orient="row"))


def plan(sql, **extra):
    return {
        "can_answer": True, "reason": "", "sql": sql, "chart_type": "line", "x_column": "month", "y_column": "revenue",
        "color_column": "", "title": "Revenue", "measure": "revenue", "assumptions": [], "followups": [], **extra,
    }


async def ask(db, user, ds, question, **options):
    return await run_ai_query(db=db, user=user, dataset=ds, question=question, conversation_history=[], **options)


@pytest.mark.parametrize(("where", "first", "last", "phrase"), [
    ("", "2026-05-11", "2026-12-23", ""),
    ("WHERE region = 'West'", "2026-05-11", "2026-12-23", ""),
    ("WHERE order_date >= DATE '2026-11-01' AND order_date < DATE '2026-12-01'", "2026-11-01", "2026-11-30", "in November 2026"),
    ("WHERE (order_date >= '2026-11-01' AND order_date < '2026-12-01') AND (region = 'West' OR region = 'East')",
     "2026-11-01", "2026-11-30", "in November 2026"),
    ("WHERE order_date BETWEEN '2026-07-01' AND '2026-09-30' AND region = 'West'", "2026-07-01", "2026-09-30", "in Q3 2026"),
    ("WHERE order_date = DATE '2026-12-04'", "2026-12-04", "2026-12-04", "on 4 December 2026"),
    (f"WHERE date_trunc('month', order_date) = {THIS_MONTH} - INTERVAL 1 MONTH", "2026-11-01", "2026-11-30", "in November 2026"),
    (f"WHERE order_date >= {THIS_MONTH} - INTERVAL 3 MONTH AND order_date < {THIS_MONTH}",
     "2026-09-01", "2026-11-30", "from September to November 2026"),
    (f"WHERE CAST(order_date AS DATE) >= {THIS_MONTH}", "2026-12-01", "2026-12-23", "from 1 to 23 December 2026"),
    (f'WHERE "order_date" > {LATEST} - INTERVAL 90 DAY', "2026-09-25", "2026-12-23", "from 25 September to 23 December 2026"),
    ("WHERE year(order_date) = 2026", "2026-05-11", "2026-12-23", ""),
    ("WHERE order_date IS NOT NULL AND order_date <= '2026-05-31'", "2026-05-11", "2026-05-31", "from 11 to 31 May 2026"),
])
async def test_the_days_behind_a_query(orders, where, first, last, phrase):
    found = await periods.covered(orders, f"SELECT date_trunc('month', order_date) AS m, SUM(revenue) FROM data {where} GROUP BY 1")
    assert (str(found.first), str(found.last), found.phrase) == (first, last, phrase)
    assert periods.Covers.from_dict(found.as_dict()) == found


@pytest.mark.parametrize("sql", [
    "SELECT SUM(revenue) FROM data",  # no date in it
    f"SELECT SUM(revenue) FROM data WHERE date_diff('day', order_date, {LATEST}) < 90",
    "SELECT SUM(revenue) FROM data WHERE order_date = DATE '2026-11-01' OR order_date = DATE '2026-12-01'",
    "SELECT SUM(revenue) FROM data WHERE day(order_date) <= 10",
    "WITH a AS (SELECT SUM(revenue) r FROM data WHERE order_date < '2026-11-01'), "
    "b AS (SELECT SUM(revenue) r FROM data WHERE order_date >= '2026-11-01') SELECT a.r / b.r FROM a, b",
    "SELECT SUM(revenue) FROM data WHERE order_date > '2027-01-01'",
])
async def test_when_the_days_cannot_be_told(orders, sql):
    assert await periods.covered(orders, sql) is None


async def test_a_share_of_everything_is_not_named_after_its_filter(orders):
    sql = ("SELECT SUM(revenue) / (SELECT SUM(revenue) FROM data) AS share_pct FROM data "
           "WHERE order_date >= '2026-11-01' AND order_date < '2026-12-01'")
    assert (await periods.covered(orders, sql)).phrase == ""


async def test_part_months_are_kept_from_the_model_and_named(db, test_user, orders, fake_ai):
    fake_ai.replies = [
        plan(MONTHLY, color_column="region"),
        "Monthly revenue by region tracks the performance of the East and West regions from May 2026 to December 2026. "
        "West had the highest month, with 3,100 in July 2026.",
    ]
    a = await ask(db, test_user, orders, "Monthly revenue by region")
    sent = fake_ai.requests[1].user_prompt
    assert "2026-05-01" not in sent and "2026-12-01" not in sent and "2026-06-01" in sent
    assert a.insight == (
        "West had the highest month, with 3,100 in July 2026. May and December 2026 are not whole months, so they are left out."
    )
    assert a.evidence["part_periods"] == [
        {"value": "2026-05-01", "label": "May 2026"}, {"value": "2026-12-01", "label": "December 2026"},
    ]
    assert len(a.result_data["rows"]) == 16  # the chart still has them


async def test_a_figure_from_a_part_month_is_not_accepted(db, test_user, orders, fake_ai):
    fake_ai.replies = [plan(MONTHLY), "East had the lowest month, 1,890 in May 2026."]
    a = await ask(db, test_user, orders, "Monthly revenue by region")
    assert "1,890" not in a.insight and "1,890" in str(a.evidence["checks"])


async def test_a_question_about_the_part_month_is_answered(db, test_user, orders, fake_ai):
    fake_ai.replies = [plan(MONTHLY), "West made 2,300 in December 2026."]
    a = await ask(db, test_user, orders, "How is December going by region, month by month?")
    assert "2026-12-01" in fake_ai.requests[1].user_prompt
    assert a.insight == "West made 2,300 in December 2026. May and December 2026 are not whole months."


async def test_the_first_plain_sentence_leaves_them_out_too(db, test_user, orders, fake_ai):
    fake_ai.replies = [plan(MONTHLY.replace("SUM", "MAX"))]
    a = await ask(db, test_user, orders, "Monthly revenue by region", staged=True)
    assert a.evidence["wording"] == "pending"
    assert a.insight == "The answer is in the table. May and December 2026 are not whole months, so they are left out."


@pytest.mark.parametrize(("split", "expected"), [
    ("COUNT(*) AS orders", "July 2026 had the highest revenue, 5,890."),
    ("region", "The highest revenue is 3,100, for West in July 2026."),
])
async def test_a_plain_sentence_names_the_month_and_the_place(db, test_user, orders, fake_ai, split, expected):
    by = "1, 2" if split == "region" else "1"
    sql = (f"SELECT date_trunc('month', order_date) AS month, {split}, SUM(revenue) AS revenue FROM data "
           f"WHERE order_date < '2026-08-01' GROUP BY {by} ORDER BY 1")
    fake_ai.replies = [plan(sql)]
    a = await ask(db, test_user, orders, "Monthly revenue", staged=True)
    assert a.insight == f"{expected} The table has the rest. May 2026 is not a whole month, so it is left out."


@pytest.mark.parametrize(("measure", "where", "expected"), [
    ("revenue in last month", f"date_trunc('month', order_date) = {THIS_MONTH} - INTERVAL 1 MONTH",
     "Revenue in November 2026 was 5,700."),
    ("revenue", "order_date >= '2026-11-01' AND order_date < '2026-12-01'", "Revenue in November 2026 was 5,700."),
    ("revenue in October 2026", "order_date >= '2026-11-01' AND order_date < '2026-12-01'", "Revenue in November 2026 was 5,700."),
    ("revenue this month", f"order_date >= {THIS_MONTH}", "Revenue from 1 to 23 December 2026 was 4,370."),
    ("revenue over the last 90 days", f"date_diff('day', order_date, {LATEST}) < 30", "Revenue was 5,700."),
])
async def test_a_period_is_named_by_its_dates(db, test_user, orders, fake_ai, measure, where, expected):
    fake_ai.replies = [plan(f"SELECT SUM(revenue) AS revenue FROM data WHERE {where}", measure=measure)]
    assert (await ask(db, test_user, orders, "How much did we sell last month?")).insight == expected


async def test_a_ranking_says_which_days_it_is_about(db, test_user, orders, fake_ai):
    sql = f"SELECT region, SUM(revenue) AS revenue FROM data WHERE order_date >= {THIS_MONTH} GROUP BY 1 ORDER BY 2 DESC"
    fake_ai.replies = [plan(sql, measure="revenue this month")]
    assert (await ask(db, test_user, orders, "Best region this month?")).insight.startswith(
        "West has the higher revenue from 1 to 23 December 2026, 2,300 against 2,070 for East"
    )


@pytest.mark.parametrize(("order", "expected"), [
    ("", "May 2026 had the lowest revenue, 3,990, although it is not a whole month."),
    ("DESC", "July 2026 had the highest revenue, 5,890."),
])
async def test_the_worst_month_may_only_have_begun(db, test_user, orders, fake_ai, order, expected):
    sql = f"SELECT date_trunc('month', order_date) AS month, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 2 {order}, 1 LIMIT 1"
    fake_ai.replies = [plan(sql, measure="month with the lowest revenue")]
    assert (await ask(db, test_user, orders, "Which month was worst?")).insight == expected


async def test_a_series_that_was_cut_short_is_not_described_as_whole(db, test_user, orders, fake_ai):
    daily = "SELECT order_date, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1 {} LIMIT 20"
    fake_ai.replies = [plan(daily.format("")), "Sales were steady.", plan(daily.format("DESC"))]
    assert (await ask(db, test_user, orders, "Revenue by day")).evidence["written_by"] == "fake-model"
    newest = await ask(db, test_user, orders, "Revenue for each date, newest first")
    assert newest.insight.endswith("between 4 December 2026 and 23 December 2026.")


def test_weeks_quarters_and_years():
    day = date
    assert periods.not_whole([day(2026, 5, 11), day(2026, 12, 21)], "week") == (
        "The weeks of 11 May and 21 Dec 2026 are not whole weeks."
    )
    assert periods.not_whole([day(2026, 4, 1)], "quarter") == "Q2 2026 is not a whole quarter."
    assert periods.not_whole([day(2025, 1, 1), day(2026, 1, 1)], "year") == "2025 and 2026 are not whole years."
    assert periods.not_whole([day(2025, 12, 1), day(2026, 12, 1)], "month", left_out=True) == (
        "December 2025 and December 2026 are not whole months, so they are left out."
    )


def test_columns_that_are_not_periods():
    covers = (date(2026, 5, 11), date(2026, 12, 23))
    trunc = "SELECT date_trunc('month', d)"
    assert periods.parts(trunc, [[["a"], "2026-05-01"], [{}, "2026-06-01"]], covers).column == 1
    assert periods.parts(trunc, [["2026-05-11", 1]], covers) is None  # a first order date, not a month
    assert periods.parts("SELECT order_date", [["2026-05-01", 1], ["2026-05-02", 1]], covers) is None
    assert periods.parts(trunc, [], covers) is None


@pytest.mark.parametrize(("latest", "week", "month", "quarter", "year"), [
    # A Wednesday, so nothing it falls in is over.
    (date(2026, 12, 23), "2026-12-14 to 2026-12-20", "2026-11-01 to 2026-11-30", "2026-07-01 to 2026-09-30", "2025-01-01 to 2025-12-31"),
    # The data ends with the month, so that month is the last one.
    (date(2026, 11, 30), "2026-11-23 to 2026-11-29", "2026-11-01 to 2026-11-30", "2026-07-01 to 2026-09-30", "2025-01-01 to 2025-12-31"),
    (date(2026, 12, 31), "2026-12-21 to 2026-12-27", "2026-12-01 to 2026-12-31", "2026-10-01 to 2026-12-31", "2026-01-01 to 2026-12-31"),
    # Early in a year, and in a leap year.
    (date(2028, 3, 5), "2028-02-28 to 2028-03-05", "2028-02-01 to 2028-02-29", "2027-10-01 to 2027-12-31", "2027-01-01 to 2027-12-31"),
])
def test_last_month_is_the_newest_one_that_is_over(latest, week, month, quarter, year):
    found = {g: f"{a} to {b}" for g, (a, b) in periods.last_finished(latest).items()}
    assert found == {"week": week, "month": month, "quarter": quarter, "year": year}


def test_the_model_is_told_the_dates_and_does_not_work_them_out():
    columns = [{"name": "order_date", "type": "date"}, {"name": "born", "type": "date"}]
    report = {"columns": [{"name": "order_date", "date_min": "2026-05-11", "date_max": "2026-12-23T00:00:00"},
                          {"name": "born", "date_min": "1950-01-01", "date_max": "2004-02-01"}]}
    text = prompts.dataset_context(
        schema_info={"columns": columns}, eda_report=report, metrics_yaml="", notes=None, hidden=["born"])
    assert '- by "order_date": last week is 2026-12-14 to 2026-12-20, last month is 2026-11-01 to 2026-11-30' in text
    assert "2004" not in text
