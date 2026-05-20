"""Semantic / metric layer — autogeneration (LLM + heuristic fallback) + YAML serialization."""
from __future__ import annotations

import json
import logging
import uuid
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Metric

logger = logging.getLogger(__name__)


def heuristic_metrics(schema_info: dict[str, Any], kpis: list[dict[str, Any]]) -> list[dict[str, Any]]:
    """Schema-only fallback when no LLM call is desired or LLM call fails."""
    proposed: list[dict[str, Any]] = []
    for col in schema_info.get("columns", []):
        name = col["name"]
        kind_type = col["type"]
        if kind_type == "numeric":
            proposed.append({
                "kind": "measure", "name": f"total_{name}",
                "expression": f"SUM({name})",
                "data_type": "numeric", "format": "count",
                "description": f"Total of {name}",
            })
            proposed.append({
                "kind": "measure", "name": f"avg_{name}",
                "expression": f"AVG({name})",
                "data_type": "numeric", "format": "count",
                "description": f"Average of {name}",
            })
        elif kind_type == "datetime":
            proposed.append({
                "kind": "dimension", "name": name,
                "expression": name,
                "data_type": "time", "grain": "day",
                "description": f"Time dimension on {name}",
            })
        else:
            proposed.append({
                "kind": "dimension", "name": name,
                "expression": name,
                "data_type": "categorical",
                "description": f"Categorical dimension on {name}",
            })
    return proposed


async def _llm_metrics(schema_info: dict[str, Any], kpis: list[dict[str, Any]]) -> list[dict[str, Any]] | None:
    """Ask Gemini for a semantic-layer proposal. Returns None on any failure (caller falls back)."""
    from app.services.ai.base import LLMRequest
    from app.services.ai.router import complete_with_failover

    system = """You design semantic layers (dimensions + measures) for analytics datasets.
Given a schema + sample KPIs, return a JSON ARRAY of metric proposals. Output JSON only,
no markdown.

Each metric is one of:
  {"kind": "dimension", "name": "...", "expression": "<column>", "data_type": "categorical|time", "grain": "day", "description": "..."}
  {"kind": "measure",   "name": "...", "expression": "SUM(col) / AVG(col) / COUNT(DISTINCT col)", "data_type": "numeric", "format": "currency|percent|count", "description": "..."}

Rules:
- Use snake_case names (e.g. 'total_revenue', 'unique_customers')
- One dimension per categorical or datetime column
- For each numeric column, emit at most 2 measures (sum AND avg for revenue/quantity; just sum for IDs/counts)
- If a column name looks like 'id' / '*_id' → skip measures, dimension only
- Prefer descriptive names that match how a business user would ask ('revenue' not 'total_amount')
- Max 30 metrics total"""

    user = f"COLUMNS: {json.dumps(schema_info.get('columns', []))[:4000]}\n\nKPIS: {json.dumps(kpis)[:1000]}"

    req = LLMRequest(
        system_prompt=system,
        user_prompt=user,
        response_schema={"type": "array"},
        max_tokens=2000,
        temperature=0.2,
    )
    try:
        resp = await complete_with_failover(req, kind="metric_autogen")
    except Exception as exc:
        logger.warning("LLM metric autogen failed: %s — falling back to heuristic", exc)
        return None

    # Gemini may return parsed (array) or text; handle both
    text = resp.text.strip()
    if text.startswith("```"):
        text = text.split("```")[1].lstrip("json").strip()
    try:
        arr = json.loads(text)
        if isinstance(arr, list):
            return arr
    except (json.JSONDecodeError, ValueError):
        pass
    if resp.parsed and isinstance(resp.parsed, list):
        return resp.parsed
    logger.warning("LLM metric autogen returned non-JSON: %s", text[:200])
    return None


async def autogenerate_metrics(
    db: AsyncSession,
    *,
    dataset_id: uuid.UUID,
    schema_info: dict[str, Any],
    kpis: list[dict[str, Any]],
) -> list[Metric]:
    """Idempotent. Tries LLM proposal first; falls back to heuristic on any failure."""
    res = await db.execute(select(Metric).where(Metric.dataset_id == dataset_id))
    existing = list(res.scalars())
    if existing:
        return existing

    proposed = await _llm_metrics(schema_info, kpis)
    if not proposed:
        proposed = heuristic_metrics(schema_info, kpis)

    created: list[Metric] = []
    seen_names: set[str] = set()
    for p in proposed[:30]:
        name = (p.get("name") or "").strip()
        if not name or name in seen_names:
            continue
        kind = p.get("kind")
        expression = (p.get("expression") or "").strip()
        if kind not in ("dimension", "measure") or not expression:
            continue
        seen_names.add(name)
        m = Metric(
            dataset_id=dataset_id,
            kind=kind,
            name=name,
            expression=expression,
            data_type=p.get("data_type"),
            grain=p.get("grain"),
            format=p.get("format"),
            description=p.get("description"),
        )
        db.add(m)
        created.append(m)
    await db.commit()
    for m in created:
        await db.refresh(m)
    return created


async def list_metrics(db: AsyncSession, dataset_id: uuid.UUID) -> list[Metric]:
    res = await db.execute(select(Metric).where(Metric.dataset_id == dataset_id))
    return list(res.scalars())


async def create_metric(
    db: AsyncSession, *, dataset_id: uuid.UUID, payload: dict[str, Any]
) -> Metric:
    m = Metric(
        dataset_id=dataset_id,
        kind=payload["kind"],
        name=payload["name"],
        expression=payload["expression"],
        data_type=payload.get("data_type"),
        grain=payload.get("grain"),
        format=payload.get("format"),
        description=payload.get("description"),
    )
    db.add(m)
    await db.commit()
    await db.refresh(m)
    return m


async def update_metric(
    db: AsyncSession, *, metric_id: uuid.UUID, payload: dict[str, Any]
) -> Metric | None:
    m = await db.get(Metric, metric_id)
    if not m:
        return None
    for k in ("kind", "name", "expression", "data_type", "grain", "format", "description"):
        if k in payload and payload[k] is not None:
            setattr(m, k, payload[k])
    await db.commit()
    await db.refresh(m)
    return m


async def delete_metric(db: AsyncSession, *, metric_id: uuid.UUID) -> bool:
    m = await db.get(Metric, metric_id)
    if not m:
        return False
    await db.delete(m)
    await db.commit()
    return True


def metrics_to_yaml(metrics: list[Metric]) -> str:
    """Compact YAML the LLM ingests in the system prompt."""
    if not metrics:
        return "# No metrics defined for this dataset yet.\n"
    payload = {
        "dimensions": [
            {"name": m.name, "expression": m.expression, "type": m.data_type, "description": m.description}
            for m in metrics if m.kind == "dimension"
        ],
        "measures": [
            {"name": m.name, "expression": m.expression, "format": m.format, "description": m.description}
            for m in metrics if m.kind == "measure"
        ],
    }
    return yaml.safe_dump(payload, sort_keys=False, default_flow_style=False)


def metrics_to_json(metrics: list[Metric]) -> str:
    """JSON variant for prompt — slightly smaller token count than YAML for many fields."""
    return json.dumps([
        {
            "kind": m.kind, "name": m.name, "expression": m.expression,
            "data_type": m.data_type, "format": m.format,
            "description": m.description,
        } for m in metrics
    ])
