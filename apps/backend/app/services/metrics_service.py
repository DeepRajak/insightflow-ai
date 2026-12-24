"""Semantic / metric layer — autogeneration (LLM + heuristic fallback) + YAML serialization."""
from __future__ import annotations

import logging
import re
import uuid
from typing import Any

import yaml
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset, Metric
from app.services.profile import build_profile, humanise, quote

logger = logging.getLogger(__name__)

_AGGREGATE = re.compile(r"\b(sum|avg|count|min|max|median|mode|quantile\w*|stddev\w*|var\w*|approx_\w+)\s*\(", re.IGNORECASE)


_METRICS_SCHEMA: dict[str, Any] = {
    "type": "object",
    "additionalProperties": False,
    "properties": {
        "metrics": {
            "type": "array",
            "items": {
                "type": "object",
                "additionalProperties": False,
                "properties": {
                    "kind": {"type": "string", "enum": ["dimension", "measure"]},
                    "name": {"type": "string"},
                    "expression": {"type": "string"},
                    "data_type": {"type": "string", "enum": ["categorical", "time", "numeric"]},
                    "format": {"type": "string", "enum": ["currency", "percent", "count", "none"]},
                    "description": {"type": "string"},
                },
                "required": ["kind", "name", "expression", "data_type", "format", "description"],
            },
        }
    },
    "required": ["metrics"],
}

_METRICS_SYSTEM = """You define the measures and dimensions of one table, named data, in DuckDB SQL.

- Dimension: one per category or date column. expression is the column name in double quotes.
- Measure: an aggregate a business owner would ask for by name. Prefer these forms, which can
  be broken down by segment: SUM("a"), AVG("a"), COUNT(*), COUNT(DISTINCT "id"), SUM("a") / SUM("b").
- Never sum prices, rates, percentages, scores or identifiers.
- name: snake_case, the word people use, such as revenue or average_order_value.
- description: one plain sentence saying exactly what is counted.
- At most 20 in total. Leave out anything you are unsure about."""


def heuristic_metrics(dataset: Dataset) -> list[dict[str, Any]]:
    """Measures and dimensions worked out from the columns alone."""
    profile = build_profile(dataset)
    out: list[dict[str, Any]] = []
    for m in profile.measures:
        average = bool(m.denominator)
        out.append({
            "kind": "measure", "name": f"average_{m.key}" if average else m.key,
            "expression": f"AVG({quote(m.column)})" if average and m.column else m.expression,
            "data_type": "numeric", "format": "currency" if m.format == "currency" else "count",
            "description": m.label if m.key == "row_count" or average else f"Total {m.label.lower()}",
        })
    out += [
        {"kind": "dimension", "name": c, "expression": quote(c), "data_type": "time",
         "grain": "day", "description": f"Date: {humanise(c).lower()}"}
        for c in profile.time_columns
    ]
    out += [
        {"kind": "dimension", "name": c, "expression": quote(c), "data_type": "categorical",
         "description": humanise(c)}
        for c in profile.dimensions
    ]
    return out


async def _llm_metrics(dataset: Dataset) -> list[dict[str, Any]] | None:
    """Ask the model for definitions. None means "use the heuristic"."""
    from app.services import privacy
    from app.services.ai import prompts
    from app.services.ai.base import LLMRequest
    from app.services.ai.router import complete_with_failover

    context = prompts.dataset_context(
        schema_info=dataset.schema_info or {}, eda_report=dataset.eda_report,
        metrics_yaml="(none yet)", notes=dataset.context_notes, hidden=privacy.hidden_columns(dataset),
    )
    try:
        resp = await complete_with_failover(
            LLMRequest(
                system_prompt=_METRICS_SYSTEM, user_prompt=context,
                response_schema=_METRICS_SCHEMA, max_tokens=3000, effort="low",
            ),
            kind="metric_autogen",
        )
    except Exception as exc:
        logger.warning("Measure drafting unavailable, using column names: %s", exc)
        return None
    return (resp.parsed or {}).get("metrics") or None


async def check_expression(dataset: Dataset, kind: str, expression: str) -> str | None:
    """Run the expression once. Returns an error message, or None when it works."""
    from app.services import query_service

    sql = f"SELECT {expression} AS value FROM data LIMIT 1"
    try:
        await query_service.run_untrusted_sql(dataset, sql)
    except query_service.QueryError as exc:
        return str(exc).splitlines()[0]
    if kind == "measure" and not _AGGREGATE.search(expression):
        return "A measure has to add something up, for example SUM(\"revenue\") or COUNT(*)."
    return None


async def autogenerate_metrics(db: AsyncSession, *, dataset: Dataset) -> list[Metric]:
    """Draft a semantic layer, keeping only definitions that run. Leaves existing ones alone."""
    existing = await list_metrics(db, dataset.id)
    if existing:
        return existing

    proposed = await _llm_metrics(dataset) or heuristic_metrics(dataset)
    created: list[Metric] = []
    seen: set[str] = set()
    for p in proposed[:30]:
        name, expression = (p.get("name") or "").strip()[:100], (p.get("expression") or "").strip()
        kind = p.get("kind")
        if not name or name in seen or kind not in ("dimension", "measure") or not expression:
            continue
        problem = await check_expression(dataset, kind, expression)
        if problem:
            logger.info("Dropped drafted %s %s: %s", kind, name, problem)
            continue
        seen.add(name)
        fmt = p.get("format")
        m = Metric(
            dataset_id=dataset.id, kind=kind, name=name, expression=expression,
            data_type=p.get("data_type"), grain=p.get("grain"),
            format=None if fmt == "none" else fmt, description=p.get("description"),
        )
        db.add(m)
        created.append(m)
    await db.commit()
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
