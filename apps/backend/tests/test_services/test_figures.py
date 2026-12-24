"""Figures and sentences that are written without a model: what they say has to be true for odd numbers too."""
from __future__ import annotations

import json
from datetime import date, timedelta
from types import SimpleNamespace

import polars as pl
import pytest
from sqlalchemy import update
from sqlalchemy.ext.asyncio import async_sessionmaker

from app.models import Dataset, Metric, Query
from app.services import data_guard, insights_service, kpi_service, pipeline
from app.services.ai import prompts, wording
from app.services.ai.service import generate_eda_summary, run_ai_query
from app.services.cleaning_service import clean_dataframe
from app.services.profile import Measure, build_profile
from tests.data.shop import shop_frame


async def define(db, ds, name, expression, fmt="count"):
    db.add(Metric(dataset_id=ds.id, kind="measure", name=name, expression=expression, format=fmt))
    await db.commit()
    from app.services import metrics_service

    return build_profile(ds, await metrics_service.list_metrics(db, ds.id))


# ── The latest figures ────────────────────────────────────────────────


async def test_the_same_series_is_shown_once_under_its_own_name(db, shop):
    profile = await define(db, shop, "order_count", 'COUNT(DISTINCT "order_id")')
    assert {"order_count", "row_count"} <= {m.key for m in profile.measures[:4]}
    keys = [m["key"] for m in (await insights_service.compute_pulse(shop, profile))["metrics"]]
    assert "order_count" in keys and "row_count" not in keys


async def test_one_broken_definition_does_not_empty_the_page(db, shop):
    profile = await define(db, shop, "share_kept", 'SUM("nope") / COUNT(*)')
    pulse = await insights_service.compute_pulse(shop, profile)
    assert {"revenue", "quantity"} <= {m["key"] for m in pulse["metrics"]} and "reason" not in pulse


async def test_an_average_keeps_its_decimals(load):
    days = [date(2026, 1, 1) + timedelta(days=i) for i in range(60)]
    frame = pl.DataFrame({
        "order_date": days, "revenue": [50.0, 54.0] * 30, "discount_pct": [0.0, 4.0] * 30, "units": [2] * 60,
    })
    ds = await load(frame)
    shown = {k["label"]: k["value"] for k in await kpi_service.generate_kpis(ds, build_profile(ds))}
    assert shown["Average discount %"] == "2.0" and shown["Total units"] == 120
    assert shown["Average revenue per row"] == "52.0"


# ── Findings ──────────────────────────────────────────────────────────

REVENUE = Measure("revenue", "Revenue", "sum", 'SUM("revenue")', format="currency", column="revenue")
WEEK = SimpleNamespace(grain="week", measure=REVENUE, current=SimpleNamespace(phrase="the week of 3 Aug 2026"))


@pytest.mark.parametrize(("finding", "head", "path", "segment", "expected"), [
    ({"kind": "segment", "change_pct": None}, {"change_pct": 0.01, "change": 1}, [],
     {"segment": "West", "current": 500, "baseline": 0},
     "Revenue in West rose in the week of 3 Aug 2026, from $0 to $500. The total barely moved, which hides it."),
    ({"kind": "segment", "change_pct": -80.0}, {"change_pct": -3.2, "change": -1}, [],
     {"segment": "West", "current": 20, "baseline": 100},
     "Revenue in West fell 80% in the week of 3 Aug 2026, from $100 to $20. The total moved -3.2%, which hides it."),
    ({"kind": "anomaly", "change_pct": -20.0}, {"change": -200, "current": 800, "baseline": 1000},
     [{"segment": "West", "share": 130.0}], None,
     "Revenue fell 20.0% in the week of 3 Aug 2026, from $1,000 to $800. "
     "West fell by more than the total."),
    ({"kind": "anomaly", "change_pct": -20.0}, {"change": -200, "current": 800, "baseline": 1000},
     [{"segment": "West", "share": 64.0}], None,
     "Revenue fell 20.0% in the week of 3 Aug 2026, from $1,000 to $800. West accounts for 64% of the change."),
    ({"kind": "anomaly", "change_pct": -20.0}, {"change": -200, "current": 800, "baseline": 1000},
     [{"segment": "West", "share": 100.5}], None,
     "Revenue fell 20.0% in the week of 3 Aug 2026, from $1,000 to $800. West accounts for nearly all of the change."),
    ({"kind": "anomaly", "change_pct": -20.0}, {"change": -200, "current": 800, "baseline": 1000},
     [{"segment": "West", "share": 100.6}], None,
     "Revenue fell 20.0% in the week of 3 Aug 2026, from $1,000 to $800. West fell by more than the total."),
])
def test_a_finding_says_what_the_numbers_say(finding, head, path, segment, expected):
    assert insights_service._sentence(finding, REVENUE, WEEK, head, path, "$", segment) == expected


async def test_a_scheduled_check_does_not_undo_what_a_person_started(db, test_engine, shop, monkeypatch):
    other = async_sessionmaker(bind=test_engine)
    shop.source_type, shop.eda_status = "postgres", "failed"
    await db.commit()

    async def refreshed(*args, **kwargs):
        return None

    async def scan(*args):
        async with other() as session:  # someone hides a column while the check runs
            await session.execute(update(Dataset).where(Dataset.id == shop.id).values(eda_status="pending"))
            await session.commit()
        return []

    monkeypatch.setattr(pipeline, "refresh_dataset", refreshed)
    monkeypatch.setattr(insights_service, "scan_dataset", scan)
    await insights_service._check_one(db, shop.id)
    await db.refresh(shop)
    assert shop.eda_status == "pending"


# ── The data guard ────────────────────────────────────────────────────


async def test_an_older_file_does_not_say_that_its_last_week_sold_nothing(db, load, shop):
    """The week a file ends in is not finished, so it is not in that file's history."""
    await load(shop_frame(extra_days=0).filter(pl.col("order_date") < date(2026, 7, 31)), into=shop)
    texts = [c["text"] for c in (await data_guard.latest(db, shop.id)).changes]
    assert not [t for t in texts if "now $0" in t or "now 0" in t], texts


async def test_from_nothing_to_something_has_no_percentage():
    def state(total):
        return {"limited": False, "newest_first": False, "columns": {}, "history": {
            "time_column": "d", "grain": "month", "first": "2026-01-01", "current": "2026-04-01",
            "measures": {"revenue": {"label": "Revenue", "format": "number", "currency": "", "expression": "x",
                                     "totals": {"2026-01-01": total, "2026-02-01": 5.0, "2026-03-01": 6.0}}},
        }}

    change = data_guard._restated(state(0), state(70.0))[0]
    assert change["text"] == "Revenue for January 2026 was 0 at the last load and is now 70."
    assert change["severity"] == "critical" and change["periods"][0]["change_pct"] is None


async def test_the_share_of_rows_counts_blank_ones(db, load):
    frame = shop_frame().with_row_index("i").with_columns(
        pl.when(pl.col("i") % 2 == 0).then(pl.col("region")).alias("region")
    ).drop("i")
    ds = await load(frame)
    await load(frame.filter(pl.col("region").is_null() | (pl.col("region") != "West")), into=ds)
    gone = next(c for c in (await data_guard.latest(db, ds.id)).changes if c["kind"] == "label_gone")
    west = (frame["region"] == "West").sum() / len(frame) * 100
    assert f"It was {west:.0f}% of rows." in gone["text"]


# ── Text the database refuses ─────────────────────────────────────────


def test_the_character_zero_is_left_out():
    """Postgres refuses it. SQLite, which the tests use, does not."""
    df, report = clean_dataframe(pl.DataFrame({"na\x00me": ["a\x00b", "\x00", "c"], "n": ["1\x00", "2", "3"]}))
    assert df.rows() == [("ab", 1), (None, 2), ("c", 3)]
    assert "\\u0000" not in json.dumps(report)


# ── The summary of a dataset ──────────────────────────────────────────


async def test_the_summary_does_not_greet_or_repeat_the_page(fake_ai):
    fake_ai.replies = ["Welcome to your dataset, Shop, which has 12 columns! Each row is one order. You can compare regions."]
    report = {"row_count": 16267, "col_count": 12, "columns": []}
    kpis = [{"label": "Rows", "value": 16267}, {"label": "Columns", "value": 12}, {"label": "Total revenue", "value": 5}]
    text = await generate_eda_summary(dataset_name="Shop", eda_report=report, kpis=kpis, warnings=[])
    assert text == "Each row is one order. You can compare regions."
    assert "16267" not in fake_ai.requests[0].user_prompt and "Total revenue" in fake_ai.requests[0].user_prompt
    assert "Do not greet" in prompts.EDA_SUMMARY_SYSTEM


@pytest.mark.parametrize(("count", "says"), [(1, "The figure"), (2, "Both figures"), (3, "All 3 figures")])
def test_the_receipt_counts_figures_like_a_person(count, says):
    from app.services.ai.service import Wording, _sign
    from app.services.evidence import Claim

    words = Wording("", [Claim("1", 1.0, False, 0.0, source="result")] * count)
    detail = _sign({"checks": [], "rows_returned": 1}, words)["checks"][0]["detail"]
    assert detail.startswith(f"{says} in the answer w")


# ── Answers ───────────────────────────────────────────────────────────


async def test_a_verified_answer_still_says_that_it_was_cut_off(db, test_user, shop, fake_ai):
    fake_ai.replies = [{
        "can_answer": True, "reason": "", "sql": 'SELECT "order_id", "revenue" FROM data ORDER BY 1', "chart_type": "table",
        "x_column": "", "y_column": "", "color_column": "", "title": "", "measure": "revenue", "assumptions": [], "followups": [],
    }]

    async def ask():
        return await run_ai_query(
            db=db, user=test_user, dataset=shop, question="List the orders", conversation_history=[], staged=True
        )

    first = await ask()
    q = await db.get(Query, first.query_id)
    q.verified_at = shop.last_refreshed
    await db.commit()
    again = await ask()
    assert first.evidence["truncated"] and again.provider == "verified" and again.evidence["truncated"]


BY = "SELECT {0}, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"
MONTH = BY.format("date_trunc('month', order_date) AS month")
YEAR = (date(2026, 1, 1), date(2026, 12, 31))


def say(rows, sql=MONTH, columns=("month", "revenue"), **rest):
    written = wording.compose(question="", measure="revenue", sql=sql, columns=list(columns), rows=rows, covers=YEAR, **rest)
    return written and written.text


def test_a_loss_after_a_profit_has_no_percentage():
    assert say([["2026-01-01", 100.0], ["2026-02-01", -50.0]]) == (
        "Revenue went from 100 in January 2026 to -50 in February 2026."
    )


def test_a_month_without_orders_could_be_the_low_point():
    text = say([["2026-01-01", 500.0], ["2026-02-01", 900.0], ["2026-03-01", 200.0], ["2026-05-01", 600.0]])
    assert "high point was February 2026" in text and "low point" not in text


def test_a_share_of_some_groups_is_not_a_share_of_the_total():
    rows = [["West", 48200.0], ["North", 30100.0], ["South", 21700.0]]
    sql = BY.format("region").replace("GROUP BY 1 ORDER BY 1", "{} GROUP BY 1 ORDER BY 2 DESC")
    assert "of the total" in say(rows, sql.format(""), ("region", "revenue"))
    assert "of the total" not in say(rows, sql.format("WHERE region <> 'East'"), ("region", "revenue"))


def test_a_tiny_change_is_not_zero():
    written = wording.compose(question="", measure="change in revenue", sql="", columns=["change_pct"], rows=[[-0.04]])
    assert written.text == "The change in revenue was a fall of 0.04%."


def test_a_rank_is_not_money():
    from app.services.ai.service import _symbol

    ds = SimpleNamespace(cleaning_report={"currency": {"revenue": "$"}})
    assert _symbol(ds, "SELECT SUM(revenue) FROM data") == "$"
    assert _symbol(ds, "SELECT region, RANK() OVER (ORDER BY SUM(revenue)) AS place FROM data GROUP BY 1") == ""
