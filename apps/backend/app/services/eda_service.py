"""The statistics shown for each column, and stored with the dataset."""
from __future__ import annotations

import datetime as dt
from itertools import combinations
from typing import Any

import polars as pl

from app.services.etl_service import _json_safe

# Every pair is stored, so 40 columns are 1,600 numbers and 500 would be 250,000.
MAX_CORRELATED = 40


def compute_eda(df: pl.DataFrame) -> dict[str, Any]:
    columns = [_describe(df[name]) for name in df.columns]
    by_type = {
        kind: [c["name"] for c in columns if c["type"] == kind] for kind in ("numeric", "datetime", "categorical")
    }
    numeric, dates, labels = by_type["numeric"], by_type["datetime"], by_type["categorical"]

    suggested_charts: list[dict[str, Any]] = []
    if dates and numeric:
        suggested_charts.append({
            "type": "line", "x": dates[0], "y": numeric[0], "title": f"{numeric[0]} over time",
        })
    if labels and numeric:
        suggested_charts.append({
            "type": "bar", "x": labels[0], "y": numeric[0], "title": f"{numeric[0]} by {labels[0]}",
        })
    if len(numeric) >= 2:
        suggested_charts.append({
            "type": "scatter", "x": numeric[0], "y": numeric[1], "title": f"{numeric[0]} vs {numeric[1]}",
        })

    # A constant column has no correlation. NaN is not valid JSON, and Postgres refuses it.
    return _json_safe({
        "row_count": df.height,
        "col_count": df.width,
        "columns": columns,
        "correlations": _correlations(df, numeric[:MAX_CORRELATED]),
        "suggested_charts": suggested_charts,
    })


def _describe(s: pl.Series) -> dict[str, Any]:
    if s.dtype.is_float():
        s = s.fill_nan(None)
    present = s.drop_nulls()
    distinct = present.n_unique()
    info: dict[str, Any] = {
        "name": s.name,
        "null_count": s.null_count(),
        "null_pct": s.null_count() / len(s) * 100 if len(s) else 0.0,
        "unique_count": distinct,
    }
    if s.dtype == pl.Boolean:
        info["type"] = "boolean"
        info["top_values"] = [{"value": str(k).lower(), "count": n} for k, n in _most_common(present, distinct)]
    elif s.dtype.is_numeric():
        info["type"] = "numeric"
        if len(present):
            info |= {
                "mean": float(present.mean()),  # type: ignore[arg-type]
                "std": float(present.std()) if len(present) > 1 else 0.0,  # type: ignore[arg-type]
                "min": float(present.min()),  # type: ignore[arg-type]
                "max": float(present.max()),  # type: ignore[arg-type]
                "p25": present.quantile(0.25, "linear"),
                "p50": present.quantile(0.50, "linear"),
                "p75": present.quantile(0.75, "linear"),
            }
    elif s.dtype == pl.Date or isinstance(s.dtype, pl.Datetime):
        info["type"] = "datetime"
        if len(present):
            first, last = _moment(present.min()), _moment(present.max())
            info |= {"date_min": str(first), "date_max": str(last), "date_range_days": (last - first).days}
    else:
        info["type"] = "categorical"
        info["top_values"] = [{"value": str(k), "count": n} for k, n in _most_common(present, distinct)]
    return info


def _moment(value: Any) -> dt.datetime:
    return value if isinstance(value, dt.datetime) else dt.datetime.combine(value, dt.time())


def _most_common(present: pl.Series, distinct: int) -> list[tuple[Any, int]]:
    """The ten most frequent values. Ties go in the order of the values, or of the rows when all differ."""
    if len(present) == distinct:
        return [(value, 1) for value in present.head(10).to_list()]
    counts = present.alias("value").value_counts(name="count")
    least = counts["count"].top_k(10).min()
    top = counts.filter(pl.col("count") >= least).sort("count", "value", descending=[True, False]).head(10)
    return list(zip(top["value"].to_list(), top["count"].to_list(), strict=True))


def _correlations(df: pl.DataFrame, names: list[str]) -> dict[str, dict[str, float]]:
    """Pearson correlation of each pair, from the rows where both have a value."""
    if len(names) < 2:
        return {}
    frame = df.select(pl.col(names).cast(pl.Float64).fill_nan(None))
    out: dict[str, dict[str, float]] = {a: dict.fromkeys(names, 1.0) for a in names}
    for a, b in combinations(names, 2):
        both = pl.col(a).is_not_null() & pl.col(b).is_not_null()
        r = frame.select(pl.corr(pl.col(a).filter(both), pl.col(b).filter(both))).item()
        out[a][b] = out[b][a] = round(float("nan") if r is None else r, 3)
    for name in names:
        if (frame[name].n_unique() - (frame[name].null_count() > 0)) < 2:
            out[name][name] = float("nan")
    return out
