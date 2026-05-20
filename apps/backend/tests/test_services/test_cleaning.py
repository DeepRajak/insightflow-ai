"""Cleaning service — null handling, type inference, dedup, outliers."""
from __future__ import annotations

import polars as pl

from app.services.cleaning_service import clean_dataframe


def test_normalizes_column_names():
    df = pl.DataFrame({"First Name": ["Ada"], "EMAIL Address": ["a@b.com"]})
    cleaned, _ = clean_dataframe(df)
    assert "first_name" in cleaned.columns
    assert "email_address" in cleaned.columns


def test_removes_exact_duplicates():
    df = pl.DataFrame({"a": [1, 2, 2, 3], "b": ["x", "y", "y", "z"]})
    cleaned, report = clean_dataframe(df)
    assert len(cleaned) == 3
    assert report["duplicates_removed"] == 1


def test_fills_numeric_nulls_with_median():
    df = pl.DataFrame({"x": [1, 2, 3, None, None]})
    cleaned, report = clean_dataframe(df)
    nulls_after = int(cleaned["x"].null_count())
    assert nulls_after == 0
    actions = [c.get("action") for c in report["columns_cleaned"]]
    assert "nulls_filled" in actions


def test_fills_low_cardinality_string_nulls_with_mode():
    df = pl.DataFrame({"colour": ["red", "red", "blue", None, "red"]})
    cleaned, _ = clean_dataframe(df)
    assert cleaned["colour"].null_count() == 0


def test_leaves_high_cardinality_text_nulls_alone():
    # 30+ unique values → string column should NOT be auto-filled.
    # NOTE: cleaning dedups exact-duplicate rows, including duplicate (None, …)
    # rows. So two None inputs collapse to one after dedup — we assert ≥ 1
    # null survives (not filled), which is what high-cardinality means here.
    vals = [f"u{i}" for i in range(30)] + [None, None]
    df = pl.DataFrame({"id": vals})
    cleaned, _ = clean_dataframe(df)
    assert cleaned["id"].null_count() >= 1, "High-cardinality string nulls must NOT be auto-filled"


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
