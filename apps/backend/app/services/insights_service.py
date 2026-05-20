"""Insights Agent — anomaly + trend detection with LLM-written narratives.

For Profile B MVP we use a deliberately simple statistical pipeline:
  - Anomaly: z-score > 2.5 on the most recent point vs. trailing mean/std
  - Trend: simple linear regression slope significance over the recent window

LLM-as-forecaster (Claude/Gemini per directive §5B.1) is the better approach but
needs a real time-series column. The fallback heuristics here run anywhere.
"""
from __future__ import annotations

import logging
import math
import uuid
from typing import Any

import duckdb
import pandas as pd
import polars as pl
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.services import etl_service

logger = logging.getLogger(__name__)


async def _load_df(dataset: Dataset) -> pl.DataFrame:
    return await etl_service.load_universal(dataset)


def _detect_anomalies(s: pd.Series) -> dict[str, Any] | None:
    s = s.dropna()
    if len(s) < 10:
        return None
    mean = float(s[:-1].mean())
    std = float(s[:-1].std() or 0)
    if std == 0 or math.isnan(std):
        return None
    last = float(s.iloc[-1])
    z = (last - mean) / std
    if abs(z) < 2.5:
        return None
    return {
        "kind": "anomaly",
        "severity": "warning" if abs(z) < 4 else "critical",
        "actual": last,
        "expected": mean,
        "z_score": round(z, 2),
        "delta_pct": round(((last - mean) / mean) * 100, 1) if mean != 0 else None,
    }


def _detect_trend(s: pd.Series) -> dict[str, Any] | None:
    s = s.dropna()
    if len(s) < 20:
        return None
    x = list(range(len(s)))
    y = list(s.astype(float).values)
    # Simple linear regression
    n = len(x)
    mx = sum(x) / n
    my = sum(y) / n
    num = sum((xi - mx) * (yi - my) for xi, yi in zip(x, y))
    den = sum((xi - mx) ** 2 for xi in x)
    if den == 0:
        return None
    slope = num / den
    intercept = my - slope * mx
    # R² for "significance"
    ss_tot = sum((yi - my) ** 2 for yi in y)
    ss_res = sum((yi - (slope * xi + intercept)) ** 2 for xi, yi in zip(x, y))
    r2 = 1 - (ss_res / ss_tot) if ss_tot > 0 else 0
    if r2 < 0.4:
        return None
    direction = "rising" if slope > 0 else "falling"
    pct_change = ((y[-1] - y[0]) / abs(y[0])) * 100 if y[0] else 0
    if abs(pct_change) < 5:
        return None
    return {
        "kind": "trend",
        "severity": "info" if abs(pct_change) < 20 else "warning",
        "direction": direction,
        "pct_change": round(pct_change, 1),
        "r2": round(r2, 2),
    }


async def _llm_narrative(
    dataset_name: str, column: str, finding: dict[str, Any]
) -> str:
    from app.services.ai.base import LLMRequest
    from app.services.ai.router import complete_with_failover

    system = """You are a data analyst. Write a single short, plain-English sentence
explaining the finding (no markdown, no header). Mention the column name, the actual
value, and the change. Be specific. Under 30 words."""
    user = (
        f"Dataset: {dataset_name}\n"
        f"Column: {column}\n"
        f"Finding: {finding}"
    )
    req = LLMRequest(system_prompt=system, user_prompt=user, max_tokens=120, temperature=0.4)
    try:
        resp = await complete_with_failover(req, kind="insight_narrative")
        return resp.text.strip().strip('"')
    except Exception as exc:
        logger.warning("Narrative gen failed: %s", exc)
        # Fallback narrative
        if finding["kind"] == "anomaly":
            return f"{column}: latest value {finding['actual']:.2f} deviates {finding['z_score']}σ from recent mean ({finding['expected']:.2f})."
        return f"{column}: {finding['direction']} trend over recent window — {finding['pct_change']}% change (R²={finding['r2']})."


async def scan_dataset(
    db: AsyncSession, dataset: Dataset, *, max_insights: int = 5
) -> list[Insight]:
    """Scan a dataset; insert any new insights; return them."""
    try:
        df = await _load_df(dataset)
    except Exception as exc:
        logger.warning("Insights scan: could not load dataset %s: %s", dataset.id, exc)
        return []

    pdf: pd.DataFrame = df.to_pandas()
    numeric_cols = [c for c in pdf.columns if pd.api.types.is_numeric_dtype(pdf[c])]
    if not numeric_cols:
        return []

    inserted: list[Insight] = []
    for col in numeric_cols[:8]:  # cap per-dataset to keep cost bounded
        s = pdf[col]
        for detector in (_detect_anomalies, _detect_trend):
            finding = detector(s)
            if not finding:
                continue
            narrative = await _llm_narrative(dataset.name, col, finding)
            insight = Insight(
                dataset_id=dataset.id,
                workspace_id=dataset.workspace_id,
                kind=finding["kind"],
                severity=finding["severity"],
                narrative=narrative,
                evidence_sql=f"SELECT {col} FROM data",
                evidence_data={"column": col, **finding},
                delivered_via=["in_app"],
            )
            db.add(insight)
            inserted.append(insight)
            if len(inserted) >= max_insights:
                break
        if len(inserted) >= max_insights:
            break

    if inserted:
        await db.commit()
        for i in inserted:
            await db.refresh(i)
    return inserted


async def run_for_cadence(cadence: str, *, max_workspace_per_run: int = 10) -> dict[str, int]:
    """Iterate over all datasets matching the cadence and scan them.

    Returns {datasets_scanned: int, insights_created: int}.
    """
    from app.database.session import AsyncSessionLocal

    counts = {"datasets_scanned": 0, "insights_created": 0}
    async with AsyncSessionLocal() as db:
        res = await db.execute(
            select(Dataset).where(
                Dataset.eda_status == "done",
                Dataset.refresh_cadence == cadence,
            )
        )
        datasets = list(res.scalars())
        # Workspace cap to protect the Gemini free-tier quota
        per_workspace: dict[uuid.UUID, int] = {}
        for ds in datasets:
            if per_workspace.get(ds.workspace_id, 0) >= max_workspace_per_run:
                continue
            per_workspace[ds.workspace_id] = per_workspace.get(ds.workspace_id, 0) + 1
            counts["datasets_scanned"] += 1
            new = await scan_dataset(db, ds)
            counts["insights_created"] += len(new)
    return counts
