"""Polars-first cleaning pipeline: normalize, type-infer, dedupe, fill nulls, flag outliers."""
from __future__ import annotations

import re
import time
from typing import Any

import polars as pl

_NORM_RE = re.compile(r"[^a-z0-9_]+")


def _normalize_col(name: str) -> str:
    s = name.strip().lower()
    s = _NORM_RE.sub("_", s)
    return s.strip("_") or "col"


def clean_dataframe(df: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Returns (cleaned_df, cleaning_report). See directive §2.3 cleaning_service for contract."""
    start = time.perf_counter()
    original_rows = len(df)

    # 1. Column name normalization
    rename_map = {c: _normalize_col(c) for c in df.columns}
    df = df.rename(rename_map)

    # 2. Type inference attempt — try datetime first, then numeric.
    # Polars raises ComputeError on mixed/ambiguous formats, so each step is wrapped.
    columns_cleaned: list[dict[str, Any]] = []
    for col in df.columns:
        if df[col].dtype != pl.Utf8:
            continue
        converted = False
        try:
            tried_dt = df[col].str.to_datetime(strict=False)
            if tried_dt.null_count() < df[col].null_count() + (len(df) // 10):
                df = df.with_columns(tried_dt.alias(col))
                columns_cleaned.append({
                    "column": col, "action": "type_converted", "detail": "string → datetime"
                })
                converted = True
        except Exception:
            pass
        if converted:
            continue
        try:
            tried_num = df[col].cast(pl.Float64, strict=False)
            if tried_num.null_count() < len(df):
                df = df.with_columns(tried_num.alias(col))
                columns_cleaned.append({
                    "column": col, "action": "type_converted", "detail": "string → numeric"
                })
        except Exception:
            pass

    # 3. Duplicate removal
    pre_dup = len(df)
    df = df.unique(keep="first")
    dupes_removed = pre_dup - len(df)

    # 4. Null filling per column type
    for col in df.columns:
        nulls_before = int(df[col].null_count())
        if nulls_before == 0:
            continue
        dtype = df[col].dtype
        if dtype in (pl.Float64, pl.Float32, pl.Int64, pl.Int32):
            median = df[col].median()
            if median is not None:
                df = df.with_columns(df[col].fill_null(median).alias(col))
                columns_cleaned.append({
                    "column": col, "action": "nulls_filled",
                    "detail": f"filled with median ({median:.2f})",
                    "nulls_before": nulls_before, "nulls_after": int(df[col].null_count()),
                })
        elif dtype == pl.Utf8 and df[col].n_unique() < 20:
            mode_vals = df[col].mode()
            # mode() can return None as a candidate if nulls dominate the column;
            # pick the first NON-NULL mode (otherwise fill_null(None) raises).
            mode_val = next((v for v in mode_vals.to_list() if v is not None), None)
            if mode_val is not None:
                df = df.with_columns(df[col].fill_null(mode_val).alias(col))
                columns_cleaned.append({
                    "column": col, "action": "nulls_filled",
                    "detail": f"filled with mode ('{mode_val}')",
                    "nulls_before": nulls_before, "nulls_after": int(df[col].null_count()),
                })

    # 5. Outlier flagging (do not remove)
    for col in df.columns:
        if df[col].dtype in (pl.Float64, pl.Float32, pl.Int64, pl.Int32):
            try:
                q1 = df[col].quantile(0.25)
                q3 = df[col].quantile(0.75)
                if q1 is None or q3 is None:
                    continue
                iqr = q3 - q1
                lo, hi = q1 - 3 * iqr, q3 + 3 * iqr
                count = int(((df[col] < lo) | (df[col] > hi)).sum())
                if count > 0:
                    columns_cleaned.append({
                        "column": col, "action": "outliers_flagged",
                        "detail": f"{count} rows beyond 3×IQR (not removed)",
                    })
            except Exception:
                pass

    report: dict[str, Any] = {
        "original_rows": original_rows,
        "duplicates_removed": dupes_removed,
        "engine": "polars",
        "duration_ms": int((time.perf_counter() - start) * 1000),
        "columns_cleaned": columns_cleaned,
    }
    return df, report
