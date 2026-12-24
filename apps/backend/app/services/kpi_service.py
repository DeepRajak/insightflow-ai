"""Headline figures for a dataset: size, period, and its main measures."""
from __future__ import annotations

from datetime import date
from typing import Any

from app.models.dataset import Dataset
from app.services import query_service
from app.services.profile import Measure, Profile, quote


def _tidy(value: Any) -> int | float:
    """129.0 reads as 129 wherever it is printed, including in what a model is given."""
    number = round(float(value), 2)
    return int(number) if number.is_integer() else number


def _average(value: Any, unit: str) -> dict[str, Any]:
    """An average of 2 reads as a count, so a small one keeps its decimals: 2.0."""
    number = _tidy(value)
    if isinstance(number, float) or abs(number) >= 100:
        return {"value": number, "unit": unit}
    return {"value": f"{'-' if number < 0 else ''}{unit}{abs(number)}{'.00' if unit else '.0'}", "unit": ""}


async def generate_kpis(dataset: Dataset, profile: Profile) -> list[dict[str, Any]]:
    types = {c["name"]: c["type"] for c in (dataset.schema_info or {}).get("columns", [])}
    # The column may have changed type since the measure was defined.
    measures = [
        m for m in profile.measures
        if m.column in types and (m.kind == "distinct" or types[m.column] == "numeric")
    ][:4]

    wanted: list[tuple[str, str]] = []  # (what it is, SQL)
    if profile.time_columns:
        t = quote(profile.time_columns[0])
        wanted += [("first", f"CAST(MIN({t}) AS DATE)"), ("last", f"CAST(MAX({t}) AS DATE)")]
    wanted += [(f"measure {m.key}", m.expression) for m in measures]
    main = measures[0] if measures and profile.measures[0] is measures[0] and measures[0].kind == "sum" else None
    if main:
        wanted.append(("average", f"AVG({quote(main.column or '')})"))
    values: dict[str, Any] = {}
    if wanted:
        res = await query_service.run_sql(dataset, f"SELECT {', '.join(sql for _, sql in wanted)} FROM data")
        values = dict(zip((name for name, _ in wanted), res.rows[0], strict=True))

    kpis: list[dict[str, Any]] = [
        {"label": "Rows", "value": dataset.row_count, "unit": ""},
        {"label": "Columns", "value": dataset.col_count, "unit": ""},
    ]
    if values.get("first"):
        first, last = date.fromisoformat(values["first"]), date.fromisoformat(values["last"])
        kpis.append({"label": "Period", "value": f"{first:%d %b %Y} to {last:%d %b %Y}", "unit": ""})
    for m in measures:
        value = values[f"measure {m.key}"]
        if value is None:
            continue
        unit = _unit(m, profile)
        kpis.append({
            "label": _label(m), **(_average(value, unit) if m.kind == "ratio" else {"value": _tidy(value), "unit": unit}),
        })
        if m is main:
            kpis.append({"label": f"Average {m.label.lower()} per row", **_average(values["average"], unit)})
    return kpis


def _unit(m: Measure, profile: Profile) -> str:
    return profile.currency if m.format == "currency" else ""


def _label(m: Measure) -> str:
    adds = m.kind == "sum" and not m.label.lower().startswith("total")
    return f"Total {m.label.lower()}" if adds else m.label
