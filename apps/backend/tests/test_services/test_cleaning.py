"""Cleaning service — null handling, type inference, dedup, outliers."""
from __future__ import annotations

import re
from datetime import date, datetime

import polars as pl
import pytest

from app.services import cleaning_service
from app.services.cleaning_service import clean_dataframe


def test_normalizes_column_names():
    df = pl.DataFrame({"First Name": ["Ada"], "EMAIL Address": ["a@b.com"]})
    cleaned, _ = clean_dataframe(df)
    assert "first_name" in cleaned.columns
    assert "email_address" in cleaned.columns


def test_colliding_and_odd_names_stay_unique():
    df = pl.DataFrame({"Total $": [1], "total": [2], "TOTAL ": [3], "2024": [4], "売上": [5]})
    cleaned, report = clean_dataframe(df)
    assert cleaned.columns == ["total", "total_2", "total_3", "col_2024", "売上"]
    assert report["columns_renamed"]["Total $"] == "total"


def test_duplicate_rows_removed_only_when_an_id_proves_it():
    with_id = pl.DataFrame({"order_id": ["a", "b", "b"], "price": [4, 5, 5]})
    cleaned, report = clean_dataframe(with_id)
    assert len(cleaned) == 2 and report["duplicates_removed"] == 1

    two_coffees = pl.DataFrame({"item": ["coffee", "coffee", "tea"], "price": [4, 4, 3]})
    cleaned, report = clean_dataframe(two_coffees)
    assert len(cleaned) == 3 and report["duplicates_removed"] == 0
    assert "exact copy" in report["warnings"][0]


def test_row_order_is_kept():
    df = pl.DataFrame({"order_id": list(range(500)) + [0]})
    cleaned, _ = clean_dataframe(df)
    assert cleaned["order_id"].to_list() == list(range(500))


def test_blanks_are_never_filled_in():
    df = pl.DataFrame({"revenue": ["100", "", "300", "500"], "colour": ["red", None, "red", "blue"]})
    cleaned, _ = clean_dataframe(df)
    assert cleaned["revenue"].to_list() == [100, None, 300, 500]
    assert cleaned["revenue"].sum() == 900
    assert cleaned["colour"].null_count() == 1


def test_labels_that_look_like_numbers_stay_text():
    df = pl.DataFrame({
        "sku": ["A1", "A2", "3", "A4"],
        "zip": ["02139", "10001", "94103", "60601"],
        "account": ["12345678901234567890"] * 4,
    })
    cleaned, _ = clean_dataframe(df)
    assert cleaned["sku"].to_list() == ["A1", "A2", "3", "A4"]
    assert cleaned["zip"][0] == "02139"
    assert cleaned["account"].dtype == pl.Utf8


@pytest.mark.parametrize("values,expected", [
    (["$1,200.50", "$90", "($15.00)"], [1200.5, 90.0, -15.0]),
    (["1.234,56", "12,50", "3,10"], [1234.56, 12.5, 3.1]),
    (["12%", "7.5%", "100%"], [12.0, 7.5, 100.0]),
    (["1,200", "300", "-45"], [1200, 300, -45]),
])
def test_number_formats(values, expected):
    cleaned, _ = clean_dataframe(pl.DataFrame({"amount": values}))
    assert cleaned["amount"].to_list() == expected


def test_currency_symbol_is_remembered():
    _, report = clean_dataframe(pl.DataFrame({"amount": ["€10", "€20"]}))
    assert report["currency"] == {"amount": "€"}


@pytest.mark.parametrize("values,first", [
    (["2026-01-31", "2026-02-01"], date(2026, 1, 31)),
    (["13/02/2026", "01/03/2026"], date(2026, 2, 13)),
    (["02/13/2026", "03/01/2026"], date(2026, 2, 13)),
    (["31 Jan 2026", "1 Feb 2026"], date(2026, 1, 31)),
])
def test_date_formats(values, first):
    cleaned, _ = clean_dataframe(pl.DataFrame({"when": values}))
    assert cleaned["when"][0] == first


def test_ambiguous_dates_are_flagged_and_file_order_breaks_the_tie():
    # Sorted only if read day first.
    values = ["01/02/2026", "02/02/2026", "03/02/2026", "01/03/2026"]
    cleaned, report = clean_dataframe(pl.DataFrame({"when": values}))
    assert cleaned["when"][0] == date(2026, 2, 1)
    assert "day first" in report["warnings"][0]


def test_unreadable_values_are_reported():
    values = ["5"] * 39 + ["12 units"]
    cleaned, report = clean_dataframe(pl.DataFrame({"qty": values}))
    assert cleaned["qty"].null_count() == 1
    assert "12 units" in report["warnings"][0]


def test_flags_outliers_without_removing():
    # 1..10 plus an extreme outlier; outlier should be flagged (still in df)
    vals = list(range(1, 11)) + [10_000]
    df = pl.DataFrame({"v": vals})
    cleaned, report = clean_dataframe(df)
    assert len(cleaned) == 11
    actions = [c for c in report["columns_cleaned"] if c.get("action") == "outliers_flagged"]
    assert len(actions) >= 1


def test_report_includes_metadata():
    df = pl.DataFrame({"x": [1, 2, 3]})
    _, report = clean_dataframe(df)
    assert report["engine"] == "polars"
    assert report["original_rows"] == 3
    assert isinstance(report["duration_ms"], int)


def when(values: list[str], name: str = "when"):
    cleaned, report = clean_dataframe(pl.DataFrame({name: values, "n": range(len(values))}))
    return cleaned[name], report


@pytest.mark.parametrize("value", [
    "2026-03-01 10:00:00+00", "2026-03-01 10:00:00+0000", "2026-03-01 10:00:00 UTC", "2026-03-01 10:00:00Z",
    "2026-03-01T10:00:00.000Z", "2026-03-01T10:00Z", "2026-03-01 10:00:00 +00:00", "2026-03-01 15:30:00+0530",
    "2026-03-01 02:00:00-08", "2026-03-01 06:30:00-03:30", "03/01/2026 10:00:00 UTC",
])
def test_times_with_an_offset_become_utc(value):
    column, _ = when([value, value])
    assert column.to_list() == [datetime(2026, 3, 1, 10)] * 2


def test_an_offset_can_move_a_time_to_the_next_day():
    column, report = when(["2026-03-01T23:30:00-08:00", "2026-03-02T01:00:00+02:00", "2026-03-02T01:00:00Z"])
    assert column.to_list() == [datetime(2026, 3, 2, 7, 30), datetime(2026, 3, 1, 23), datetime(2026, 3, 2, 1)]
    assert "converted to UTC" in report["columns_cleaned"][0]["detail"]
    assert report["warnings"] == []


def test_times_without_an_offset_among_others_are_pointed_out():
    column, report = when(["2026-03-01 10:00:00+02"] * 3 + ["2026-03-01 10:00:00"])
    assert column.to_list() == [datetime(2026, 3, 1, 8)] * 3 + [datetime(2026, 3, 1, 10)]
    assert report["warnings"] == ["when: 1 time had no UTC offset while others did, so they were read as UTC."]


def test_columns_that_arrive_with_a_time_zone_use_utc_too():
    zoned = pl.Series("when", [datetime(2026, 3, 1, 12)]).dt.replace_time_zone("Asia/Kolkata")
    cleaned, report = clean_dataframe(pl.DataFrame({"when": zoned}))
    assert cleaned["when"].to_list() == [datetime(2026, 3, 1, 6, 30)]
    assert cleaned.schema["when"].time_zone is None
    assert "Asia/Kolkata" in report["columns_cleaned"][0]["detail"]


@pytest.mark.parametrize("values", [
    ["Mar 2026", "Apr 2026"], ["2026-03", "2026-04"], ["2026-03-01 10:00:00 PST"] * 2, ["3/1/2026 4:05 PM"] * 2,
    ["2026.03.01", "2026.03.02"], ["Mon, 2 Mar 2026", "Tue, 3 Mar 2026"],
])
def test_dates_that_cannot_be_read_are_reported(values):
    column, report = when(values)
    assert column.to_list() == values
    assert len(report["warnings"]) == 1 and "looks like a date column" in report["warnings"][0]
    # A private column's note loses its examples by this pattern (services/pipeline.py).
    assert repr(values[0]) in report["warnings"][0]
    assert "(" not in re.sub(r" \([^)]*\)\.$", ".", report["warnings"][0])


@pytest.mark.parametrize(("name", "values"), [
    ("version", ["10.12.2024", "11.12.2024"]), ("order_id", ["2024-01-15", "2024-02-20"]),
    ("phone", ["01-02-2003", "05-06-2007"]), ("app_version", ["1.2.10", "1.3.11"]), ("release", ["2026.12.1"] * 2),
    ("product", ["AB-2024-10", "AB-2024-11"]), ("contact", ["555-12-2026", "555-13-2026"]),
])
def test_labels_are_not_read_as_dates(name, values):
    column, report = when(values, name)
    assert column.to_list() == values and report["warnings"] == []


def test_a_date_key_is_still_a_date():
    assert when(["2026-03-01", "2026-03-02"], "date_key")[0].dtype == pl.Date


def test_phone_numbers_keep_their_plus_and_spaces():
    values = ["+1 555 123 4567", "+44 20 7946 0958"]
    assert when(values, "phone_number")[0].to_list() == values


def test_long_columns_are_read_the_same_in_parts(monkeypatch):
    n = 400
    raw = pl.DataFrame({
        "order_id": [f"O-{i % 398}" for i in range(n)], "amount": [f"1.{i % 10}00,50" for i in range(n)],
        "count": [str(i) if i % 50 else "" for i in range(n)], "day": [f"{i % 28 + 1:02}/03/2026" for i in range(n)],
        "at": [f"2026-03-01 10:00:00{'+02' if i > 300 else ''}" for i in range(n)],
        "tags": [[i, i + 1] if i % 3 else None for i in range(n)],
    })
    raw = pl.concat([raw, raw.head(5)])
    whole, whole_report = clean_dataframe(raw)
    monkeypatch.setattr(cleaning_service, "_SLICE", 20)
    parts, parts_report = clean_dataframe(raw)
    assert whole.equals(parts) and whole.schema == parts.schema
    assert whole_report | {"duration_ms": 0} == parts_report | {"duration_ms": 0}
    assert whole_report["duplicates_removed"] == 5 and whole["order_id"][-1] == "O-1"


def test_raw_columns_are_let_go_one_by_one(monkeypatch):
    columns = pl.DataFrame({"a": ["1"], "b": ["2"], "c": ["3"]}).get_columns()
    left = []
    one = cleaning_service._clean_column
    monkeypatch.setattr(cleaning_service, "_clean_column", lambda s, r: (left.append(len(columns)), one(s, r))[1])
    cleaned, _ = cleaning_service.clean_columns(columns)
    assert left == [2, 1, 0] and cleaned.row(0) == (1, 2, 3)
