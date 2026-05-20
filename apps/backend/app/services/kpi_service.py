"""KPI auto-detection — column-name heuristics by domain."""
from __future__ import annotations

from typing import Any

import polars as pl


def detect_domain(columns: list[str]) -> str:
    lower = [c.lower() for c in columns]
    text = " ".join(lower)
    if any(k in text for k in ["sales", "revenue", "order", "amount", "price", "profit"]):
        return "sales"
    if any(k in text for k in ["customer", "user", "churn", "retention", "clv"]):
        return "customers"
    if any(k in text for k in ["time", "duration", "error", "throughput", "latency"]):
        return "operations"
    return "generic"


def generate_kpis(df: pl.DataFrame, domain: str) -> list[dict[str, Any]]:
    kpis: list[dict[str, Any]] = [
        {"label": "Rows", "value": len(df), "unit": "rows"},
        {"label": "Columns", "value": len(df.columns), "unit": "cols"},
    ]
    cols = {c.lower(): c for c in df.columns}

    def col(*candidates: str) -> str | None:
        for c in candidates:
            if c in cols:
                return cols[c]
        return None

    if domain == "sales":
        rev = col("revenue", "amount", "sales", "price", "total")
        if rev and df[rev].dtype in (pl.Float64, pl.Int64, pl.Float32, pl.Int32):
            total = float(df[rev].sum() or 0)
            kpis.append({"label": "Total revenue", "value": round(total, 2), "unit": "$"})
            kpis.append({
                "label": "Avg order value",
                "value": round(float(df[rev].mean() or 0), 2),
                "unit": "$",
            })
            kpis.append({
                "label": "Max single sale",
                "value": round(float(df[rev].max() or 0), 2),
                "unit": "$",
            })
    elif domain == "customers":
        cid = col("customer_id", "user_id", "id")
        if cid:
            kpis.append({
                "label": "Unique customers",
                "value": int(df[cid].n_unique()),
                "unit": "customers",
            })
    elif domain == "operations":
        for time_col in ("duration", "processing_time", "latency"):
            real = col(time_col)
            if real and df[real].dtype in (pl.Float64, pl.Int64):
                kpis.append({
                    "label": f"Avg {time_col}",
                    "value": round(float(df[real].mean() or 0), 2),
                    "unit": "ms",
                })
                break

    return kpis
