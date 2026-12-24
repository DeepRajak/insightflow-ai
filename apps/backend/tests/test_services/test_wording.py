"""Sentences written by rule: what they say, when they stay silent, and what they never mention."""
from __future__ import annotations

import random
import re
from datetime import date, timedelta

import pytest

from app.services.ai.wording import compose, keep_supported, plain, tidy_caption
from app.services.evidence import Table, check_text, unsupported

BY_REGION = "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 2 DESC"
MONTHLY = "SELECT date_trunc('month', order_date) AS month, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"
REGIONS = [["West", 48200.0], ["North", 30100.0], ["South", 21700.0], ["East", 9000.0]]
YEAR = (date(2026, 1, 1), date(2026, 12, 31))
MONTHS = [["2026-01-01", 31200.0], ["2026-02-01", 29000.0], ["2026-03-01", 44900.0], ["2026-04-01", 40100.0]]


def say(rows, *, sql=BY_REGION, columns=("region", "revenue"), measure="revenue", question="", **rest):
    written = compose(question=question, measure=measure, sql=sql, columns=list(columns), rows=rows, **rest)
    return written and written.text


@pytest.mark.parametrize(("measure", "column", "value", "expected"), [
    ("revenue in September 2026", "revenue", 402118.4, "Revenue in September 2026 was 402,118."),
    ("number of orders", "orders", 1204, "The number of orders was 1,204."),
    ("sales in March", "sales", 4000, "Sales in March were 4,000."),
    ("share of orders with a discount", "share_pct", 12.0, "The share of orders with a discount was 12%."),
    ("change in revenue from October to November 2026", "change_pct", -5.2,
     "The change in revenue from October to November 2026 was a fall of 5.2%."),
    ("revenue in 2031", "revenue", None, "There is no figure for revenue in 2031: nothing in the data matches it."),
    ("revenue, which fell", "total_revenue", 10, "Total revenue was 10."),  # it cannot know that yet
    ("revenue of 9,999", "total_revenue", 10, "Total revenue was 10."),
    (None, "avg_order_value", 52.3, "The average order value was 52.3."),
    (None, "n", 35, "The answer is 35."),
    ("year with the most orders", "order_year", 2026, "The year with the most orders was 2026."),
])
def test_one_figure(measure, column, value, expected):
    assert say([[value]], sql="SELECT", columns=[column], measure=measure) == expected


def test_a_figure_from_the_question_may_be_repeated():
    text = say([[35]], columns=["days"], measure="number of days with more than 60 orders", question="Days over 60 orders?")
    assert text == "The number of days with more than 60 orders was 35."


def test_the_currency_is_the_one_in_the_file():
    assert say([[52.3]], columns=["aov"], measure="average order value", symbol="$") == "The average order value was $52.30."


def test_one_name():
    top = "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY revenue {} LIMIT 1"
    assert say([["West", 48200]], sql=top.format("DESC")) == "West has the highest revenue, 48,200."
    assert say([["East", 9000]], sql=top.format("")) == "East has the lowest revenue, 9,000."
    name = say([["Camp Mug 2"]], columns=["product"], measure="product with the most units sold")
    assert name == "The product with the most units sold was Camp Mug 2."


def test_ranking():
    assert say(REGIONS) == (
        "West has the highest revenue, 48,200, followed by North (30,100) and South (21,700). "
        "West accounts for 44.2% of the total. East has the lowest, 9,000."
    )
    assert say(REGIONS[:2]) == "West has the higher revenue, 48,200 against 30,100 for North, a difference of 18,100."
    assert say([["a", 5], ["b", 5], ["c", 5]]) == "All three have the same revenue, 5 each."
    assert say([["a", 5], ["b", 5], ["c", 1]]).startswith("a and b share the highest revenue, 5 each.")


def test_the_measure_may_come_with_its_split():
    assert say(REGIONS[:2], measure="total revenue by region").startswith("West has the higher total revenue, 48,200")
    assert say(REGIONS[:2], measure="revenue per order").startswith("West has the higher revenue per order, ")
    assert say(REGIONS[:2], measure="regions with the highest revenue").startswith("West has the higher revenue, ")
    assert say(REGIONS[:2], columns=["region", "n"], measure=None) is None


def test_chosen_groups_are_not_the_total():
    some = "SELECT region, SUM(revenue) AS revenue FROM data WHERE region IN ('West', 'North') GROUP BY 1"
    assert "total" not in say(REGIONS, sql=some)


TOP = "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 {} LIMIT {}"


@pytest.mark.parametrize("order", [
    "ORDER BY 2 DESC", 'ORDER BY "revenue" DESC', "ORDER BY SUM(revenue) DESC NULLS LAST", "ORDER BY revenue DESC, region",
])
def test_highest_needs_a_list_sorted_by_the_figure(order):
    assert say([["West", 48200]], sql=TOP.format(order, 1)) == "West has the highest revenue, 48,200."
    assert say(REGIONS[:2], sql=TOP.format(order, 2)).startswith("West has the highest revenue, 48,200, followed by")


@pytest.mark.parametrize("sql", [
    TOP.format("ORDER BY 1 DESC", "{}"), TOP.format("ORDER BY COUNT(*) DESC", "{}"), TOP.format("", "{}"),
    TOP.format("ORDER BY 2 DESC", "{} OFFSET 1"),
    "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 HAVING SUM(revenue) < 50000",
])
def test_the_first_of_any_other_list_is_not_called_the_highest(sql):
    """The latest day is not the best day."""
    assert say([["West", 48200]], sql=sql.format(1)) is None
    assert say(REGIONS[:2], sql=sql.format(2)) is None


def test_a_limit_that_was_not_reached_cut_nothing():
    assert "East has the lowest" in say(REGIONS, sql=BY_REGION + " LIMIT 1000")


def test_a_list_cut_short_says_nothing_about_the_rest():
    for text in (say(REGIONS, sql=BY_REGION + " LIMIT 4"), say(REGIONS, truncated=True)):
        assert text == "West has the highest revenue, 48,200, followed by North (30,100) and South (21,700)."


def test_averages_have_no_total():
    assert "total" not in say(REGIONS, sql="SELECT region, AVG(revenue) AS revenue FROM data GROUP BY 1")


def test_trend():
    assert say(MONTHS, sql=MONTHLY, columns=["month", "revenue"], covers=YEAR) == (
        "Revenue went from 31,200 in January 2026 to 40,100 in April 2026, up 28.5%. "
        "The high point was March 2026, at 44,900, and the low point was February 2026, at 29,000."
    )


def test_a_month_that_is_not_over_is_not_a_fall():
    text = say(
        [*MONTHS, ["2026-05-01", 3000.0]], sql=MONTHLY, columns=["month", "revenue"],
        covers=(date(2026, 1, 1), date(2026, 5, 5)),
    )
    assert "3,000" not in text and "up 28.5%" in text
    assert text.endswith("May 2026 is not a whole month, so it is left out.")
    # Whether the first and last month are whole cannot be told, so nothing is compared.
    assert say(MONTHS, sql=MONTHLY, columns=["month", "revenue"], covers=None) is None


def test_quarters_are_not_months():
    quarters = [["2026-01-01", 100.0], ["2026-04-01", 150.0]]
    sql = MONTHLY.replace("'month'", "'quarter'") + " -- date_trunc('month', x)"
    assert say(quarters, sql=sql, columns=["q", "revenue"], covers=YEAR) == (
        "Revenue went from 100 in Q1 2026 to 150 in Q2 2026, up 50%."
    )


def test_a_list_of_the_best_days_is_not_a_trend():
    days = [["2026-03-03", 900.0], ["2026-01-09", 800.0]]
    assert say(days, sql="SELECT order_date, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 2 DESC LIMIT 2",
               columns=["order_date", "revenue"]) is None
    assert say([["2026-01-01T09:00:00", 5], ["2026-01-01T10:00:00", 4]]) is None  # hours


@pytest.mark.parametrize(("skip", "expected"), [(None, "Daily revenue averaged 1,000 between"), (9, "Daily revenue barely moved")])
def test_a_daily_average_needs_every_day(skip, expected):
    days = [[str(date(2026, 1, 1) + timedelta(days=i)), 1000.0] for i in range(30) if i != skip]
    sql = "SELECT order_date, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"
    assert say(days, sql=sql, columns=["order_date", "revenue"], measure="daily revenue").startswith(expected)


def test_percentages_move_by_points():
    text = say([["2026-01-01", 40.1], ["2026-02-01", 43.3]], sql=MONTHLY, columns=["month", "share_pct"], measure="share of new customers", covers=YEAR)
    assert text == "The share of new customers went from 40.1% in January 2026 to 43.3% in February 2026, up 3.2 points."


@pytest.mark.parametrize(("columns", "rows"), [
    (["region", "revenue", "orders"], [["West", 1, 2]]),  # two figures each
    (["region", "product", "revenue"], [["West", "Mug", 1]]),
    (["region", "revenue"], [["West", None], ["East", 2]]),
    (["region", "revenue"], [[None, 3], ["East", 2]]),  # a blank name
    (["region", "change"], [["West", -4], ["East", 2]]),  # "highest change" would mislead
    (["note"], [["a"], ["b"]]),
    (["region", "revenue"], []),
])
def test_other_shapes_are_left_to_the_model(columns, rows):
    assert say(rows, columns=columns, measure="change" if "change" in columns else "revenue") is None


def test_no_figure_and_no_word_that_is_not_in_the_result():
    """Any shape the rules accept: every figure is traced, and rows and queries are never mentioned."""
    rng = random.Random(7)
    written = 0
    for i in range(400):
        n, daily = rng.randint(2, 40), i % 2
        keys = [str(date(2026, 1, 1) + timedelta(days=d)) for d in range(n)] if daily else [f"SO-{k:03}" for k in range(n)]
        rows = [[k, round(rng.uniform(0, 5000), rng.choice([0, 2]))] for k in keys]
        in_order = BY_REGION.replace("ORDER BY 2 DESC", "ORDER BY 1")
        text = say(rows, sql=in_order if daily else rng.choice([BY_REGION, BY_REGION + " LIMIT 5"]))
        if text:
            written += 1
            assert unsupported(check_text(text, [Table(["region", "revenue"], rows)])) == [], text
            assert not re.search(r"\b(row|rows|query|limit|SQL|caused)\b", text), text
    assert written > 390


def test_plain_sentence():
    config = {"x_column": "region", "y_column": "avg_value"}
    assert plain(config, ["region", "avg_value", "n"], [["a", 2.345, 3], ["b", 3, 3]]) == (
        "b has the highest average value, 3. The table has the rest."
    )
    assert plain({}, ["region"], []) == "Nothing in the data matches this question."


def test_model_text_is_trimmed():
    assert tidy_caption("West leads. The query returned 3 rows.", "Who leads?") == "West leads."
    assert tidy_caption("There are 3 rows.", "How many rows are there?") == "There are 3 rows."
    table = [Table(["region", "revenue"], REGIONS)]
    assert keep_supported("West made 48,200. North made 77,777.", table) == "West made 48,200."
    assert keep_supported("West made 77,777. North made 30,100.", table) is None
