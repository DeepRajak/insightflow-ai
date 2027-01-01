"""Edge cases of the analysis, each one a mistake it once made: ratios, unfinished periods, odd columns, shared answers."""
from __future__ import annotations

import json
import uuid
from datetime import UTC, date, datetime, timedelta
from types import SimpleNamespace

import polars as pl
import pytest

from app.config import settings
from app.services import eda_service, etl_service, query_service
from app.services.ai import answer_cache
from app.services.cleaning_service import clean_dataframe
from app.services.connectors.newest import newest_column
from app.services.evidence import Table, check_text, unsupported
from app.services.insights_service import _stale_source, investigator_for
from app.services.investigation.engine import CannotInvestigate, Investigator
from app.services.investigation.story import plain_story
from app.services.profile import build_profile, measure_from_expression

MONDAY = date(2026, 3, 2)


def metric(name: str, expression: str, fmt: str | None = None):
    return SimpleNamespace(kind="measure", name=name, expression=expression, format=fmt)


async def prepare(df: pl.DataFrame, metrics=(), **attrs):
    df, report = clean_dataframe(df)
    ds = SimpleNamespace(
        id=uuid.uuid4(), eda_report=eda_service.compute_eda(df), schema_info=etl_service.infer_schema(df),
        row_count=len(df), cleaning_report=report, **attrs,
    )
    await query_service.prime(ds, df)
    profile = build_profile(ds, list(metrics))
    return ds, profile, investigator_for(ds, profile)


def daily(days: int, row, end: date = MONDAY + timedelta(days=69)) -> pl.DataFrame:
    """One call to `row(day_index)` per day, each returning a list of records."""
    out = []
    for i in range(days):
        day = end - timedelta(days=days - 1 - i)
        out += [{"order_date": day, **r} for r in row(i)]
    return pl.DataFrame(out)


def test_true_false_columns_are_analysed():
    df, _ = clean_dataframe(pl.DataFrame({"paid": ["true", "false", "true"], "n": [1, 2, 4]}))
    paid = eda_service.compute_eda(df)["columns"][0]
    assert paid["type"] == "boolean"
    assert {"value": "true", "count": 2} in paid["top_values"]


def test_the_analysis_is_always_valid_json():
    for frame in (pl.DataFrame({"a": [1, 1, 1], "b": [1.0, 2.0, 5.0]}), pl.DataFrame({"a": [3], "b": [4]})):
        json.dumps(eda_service.compute_eda(frame), allow_nan=False)


async def test_a_refresh_elsewhere_replaces_the_cached_copy(monkeypatch, tmp_path):
    monkeypatch.setattr(settings, "LOCAL_STORAGE_DIR", str(tmp_path))
    old, new = pl.DataFrame({"n": [1]}), pl.DataFrame({"n": [1, 2, 3]})
    ds = SimpleNamespace(id=uuid.uuid4(), workspace_id=uuid.uuid4(), last_refreshed=datetime(2026, 1, 1, tzinfo=UTC))
    await query_service.prime(ds, old)
    ds.clean_path = await query_service.save_copy(ds, new)

    count = "SELECT COUNT(*) FROM data"
    assert (await query_service.run_sql(ds, count)).rows == [[1]]
    ds.last_refreshed = datetime(2026, 1, 1)  # the same moment, as SQLite returns it
    assert (await query_service.run_sql(ds, count)).rows == [[1]]
    ds.last_refreshed = datetime(2026, 1, 2, tzinfo=UTC)  # another process refreshed it
    assert (await query_service.run_sql(ds, count)).rows == [[3]]


@pytest.mark.parametrize("a, b", [
    ("orders with revenue > 100", "orders with revenue < 100"),
    ("How many customers are there?", "Show me the customers"),
])
def test_different_questions_do_not_share_an_answer(a, b):
    assert not answer_cache.same_question(a, b)


def test_changing_a_definition_changes_the_key():
    before = answer_cache.definitions_key([metric("revenue", 'SUM("a")')], None)
    assert before == answer_cache.definitions_key([metric("revenue", 'SUM("a")')], "")
    assert before != answer_cache.definitions_key([metric("revenue", 'SUM("b")')], None)
    assert before != answer_cache.definitions_key([metric("revenue", 'SUM("a")')], "Excludes refunds")


async def test_a_ratio_over_distinct_orders_is_not_shared_out():
    def rows(i):
        return [
            {"order_id": f"o{i}-{o}", "product": p, "revenue": 10.0}
            for o in range(5) for p in (("A", "B") if i < 63 else ("A",))
        ]

    _, _, inv = await prepare(
        daily(70, rows), [metric("order_value", 'SUM("revenue") / COUNT(DISTINCT "order_id")', "currency")]
    )
    scope, partial = await inv.resolve_scope(metric="order_value")
    result = await inv.investigate(scope, partial)
    assert result["headline"]["change"] == pytest.approx(-10)
    assert result["drivers"] == [] and result["path"] == []
    text = " ".join(p["text"] for p in plain_story(result)["paragraphs"])
    assert "cannot be shared out" in text and "spread out" not in text


@pytest.mark.parametrize("expression", [
    'SUM("profit") / SUM("revenue")',
    'SUM("profit") * 100 / SUM("revenue")',
    '100.0 * SUM("profit") / NULLIF(SUM("revenue"), 0)',
    'SUM("profit") / SUM("revenue") * 100',
])
async def test_margins_are_shown_as_percentages(expression):
    def rows(i):
        return [{"region": r, "revenue": 100.0, "profit": 40.0 if i < 63 or r == "N" else 20.0} for r in "NS"]

    _, _, inv = await prepare(daily(70, rows), [metric("margin", expression, "percent")])
    scope, partial = await inv.resolve_scope(metric="margin")
    result = await inv.investigate(scope, partial)
    assert result["headline"]["baseline"] == pytest.approx(40)
    assert result["headline"]["current"] == pytest.approx(30)
    split = result["drivers"][0]
    assert sum(s["contribution"] for s in split["segments"]) == pytest.approx(-10)


def test_an_average_of_percentages_is_not_scaled_again():
    assert measure_from_expression("d", 'SUM("discount_pct") / COUNT(*)', "percent").scale == 1


async def test_an_unfinished_period_someone_picks_is_flagged():
    # Ends two days into a week.
    df = daily(72, lambda i: [{"region": "N", "revenue": 100.0}], end=MONDAY + timedelta(days=71))
    _, _, inv = await prepare(df)
    scope, partial = await inv.resolve_scope(period=MONDAY + timedelta(days=70), grain="week")
    result = await inv.investigate(scope, partial)
    complete = next(c for c in result["checks"] if c["id"] == "complete")
    assert complete["status"] == "warn" and complete["detail"].startswith("No.")
    assert result["verdict"] != "solid"


def test_today_is_never_finished_for_a_connected_source():
    today = datetime.now(UTC).date()
    tomorrow = today + timedelta(days=1)
    assert Investigator(None, None)._finished(today, tomorrow, 1)
    assert not Investigator(None, None, live=True)._finished(today, tomorrow, 1)
    assert Investigator(None, None, live=True)._finished(today, today, 1)


async def test_the_teams_definition_beats_the_column_of_the_same_name():
    df = daily(70, lambda i: [{"region": r, "revenue": 100.0, "net_revenue": 80.0} for r in "NS"])
    _, profile, _ = await prepare(df, [metric("revenue", 'SUM("net_revenue")', "currency")])
    assert profile.measure("revenue").numerator == 'SUM("net_revenue")'
    _, profile, _ = await prepare(df, [metric("revenue", "SUM(\"revenue\") FILTER (WHERE region = 'N')")])
    assert profile.measure("revenue") is None


async def test_an_average_with_nothing_before_it_is_not_compared_with_zero():
    df = daily(70, lambda i: [{"region": "N", "price": 5.0 if i >= 63 else None, "units": 1}])
    _, _, inv = await prepare(df)
    scope, partial = await inv.resolve_scope(metric="price")
    with pytest.raises(CannotInvestigate, match="nothing to compare"):
        await inv.investigate(scope, partial)


async def test_mostly_is_only_said_of_half_or_more():
    def rows(i):
        late = i >= 28  # too little history to hold each product against its own
        return [
            {"product": f"P{n:02}", "revenue": 100.0 - (50 if n == 0 else 8 if n < 20 else 0) * late}
            for n in range(20)
        ]

    _, _, inv = await prepare(daily(35, rows))
    scope, partial = await inv.resolve_scope(grain="week")
    result = await inv.investigate(scope, partial)
    headline = plain_story(result)["headline"]
    assert result["path"][0]["segment"] == "P00" and result["path"][0]["share"] < 50
    assert "mostly" not in headline and "largest part in P00" in headline


def test_invented_years_and_multiples_are_caught():
    table = Table(["month", "revenue"], [["May", 400.0], ["June", 1200.0]])
    assert unsupported(check_text("Revenue was $1987 and grew 5x.", [table])) == ["$1987", "5x"]
    assert not unsupported(check_text("In 2026 revenue grew 3x, to 1,200.", [table]))


def test_upper_case_month_names_are_dates():
    df, _ = clean_dataframe(pl.DataFrame({"when": ["15-OCT-2024", "16-OCT-2024", "17-NOV-2024"]}))
    assert df.schema["when"].is_temporal()
    df, _ = clean_dataframe(pl.DataFrame({"when": ["2024-10-15T10:00:00+05:30", "2024-10-16T10:00:00Z"]}))
    assert df.schema["when"].is_temporal()


def test_large_tables_load_by_the_date_things_happened():
    columns = [("id", "integer"), ("updated_at", "timestamp with time zone"), ("order_date", "date")]
    assert newest_column(columns) == "order_date"
    assert newest_column([("id", "bigint"), ("name", "text")]) is None


def test_part_of_a_table_is_not_called_out_of_date():
    ds = SimpleNamespace(
        id=uuid.uuid4(), workspace_id=uuid.uuid4(), source_type="postgres",
        pulse={"time_column": "order_date", "grain": "day"},
        eda_report={"columns": [{"name": "order_date", "date_max": "2020-01-01 00:00:00"}]},
        cleaning_report={},
    )
    assert _stale_source(ds) is not None
    ds.cleaning_report = {"row_limit": {"rows": 100_000, "newest_first": False}}
    assert _stale_source(ds) is None
