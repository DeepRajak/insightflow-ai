"""EDA statistics — uses pandas for ergonomic stats methods."""
from __future__ import annotations

from typing import Any

import pandas as pd
import polars as pl


def compute_eda(df: pl.DataFrame) -> dict[str, Any]:
    pdf = df.to_pandas()
    n_rows, n_cols = pdf.shape
    columns: list[dict[str, Any]] = []
    numeric_cols: list[str] = []
    suggested_charts: list[dict[str, Any]] = []

    for col in pdf.columns:
        s = pdf[col]
        col_info: dict[str, Any] = {
            "name": col,
            "null_count": int(s.isna().sum()),
            "null_pct": float(s.isna().mean() * 100) if n_rows else 0.0,
            "unique_count": int(s.nunique(dropna=True)),
        }
        if pd.api.types.is_numeric_dtype(s):
            col_info["type"] = "numeric"
            numeric_cols.append(col)
            non_null = s.dropna()
            if len(non_null):
                col_info.update({
                    "mean": float(non_null.mean()),
                    "std": float(non_null.std() or 0),
                    "min": float(non_null.min()),
                    "max": float(non_null.max()),
                    "p25": float(non_null.quantile(0.25)),
                    "p50": float(non_null.quantile(0.50)),
                    "p75": float(non_null.quantile(0.75)),
                })
        elif pd.api.types.is_datetime64_any_dtype(s):
            col_info["type"] = "datetime"
            non_null = s.dropna()
            if len(non_null):
                col_info.update({
                    "date_min": str(non_null.min()),
                    "date_max": str(non_null.max()),
                    "date_range_days": int((non_null.max() - non_null.min()).days),
                })
        else:
            col_info["type"] = "categorical"
            top = s.value_counts().head(10)
            col_info["top_values"] = [{"value": str(k), "count": int(v)} for k, v in top.items()]
        columns.append(col_info)

    correlations: dict[str, dict[str, float]] = {}
    if len(numeric_cols) >= 2:
        try:
            corr = pdf[numeric_cols].corr().round(3)
            correlations = {a: {b: float(corr.at[a, b]) for b in numeric_cols} for a in numeric_cols}
        except Exception:
            correlations = {}

    # Suggested starter charts
    date_cols = [c["name"] for c in columns if c["type"] == "datetime"]
    cat_cols = [c["name"] for c in columns if c["type"] == "categorical"]
    if date_cols and numeric_cols:
        suggested_charts.append({
            "type": "line", "x": date_cols[0], "y": numeric_cols[0],
            "title": f"{numeric_cols[0]} over time",
        })
    if cat_cols and numeric_cols:
        suggested_charts.append({
            "type": "bar", "x": cat_cols[0], "y": numeric_cols[0],
            "title": f"{numeric_cols[0]} by {cat_cols[0]}",
        })
    if len(numeric_cols) >= 2:
        suggested_charts.append({
            "type": "scatter", "x": numeric_cols[0], "y": numeric_cols[1],
            "title": f"{numeric_cols[0]} vs {numeric_cols[1]}",
        })

    return {
        "row_count": int(n_rows),
        "col_count": int(n_cols),
        "columns": columns,
        "correlations": correlations,
        "suggested_charts": suggested_charts,
    }
