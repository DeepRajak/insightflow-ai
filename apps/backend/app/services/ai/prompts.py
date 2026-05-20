"""Prompt builders — schema- and metric-aware."""
from __future__ import annotations

import json
from typing import Any

from app.services.ai.base import LLMRequest

NL_TO_SQL_SYSTEM = """You are an expert data analyst. Convert natural-language questions to
SQL queries and pick the right visualization. Output ONE JSON object matching the schema,
no markdown, no commentary.

STRICT RULES:
- Query the table named 'data'
- Prefer metric names from the SEMANTIC LAYER over guessing raw columns
- NEVER use DROP, DELETE, UPDATE, INSERT, CREATE, ALTER, ATTACH, COPY, TRUNCATE
- Always add LIMIT 1000 if no LIMIT is specified
- Use DuckDB SQL dialect

OUTPUT JSON (and nothing else):
{
  "sql": "SELECT ...",
  "chart_type": "bar|line|pie|scatter|heatmap|histogram|area|table",
  "chart_config": {
    "x_column": "...",
    "y_column": "...",
    "title": "...",
    "color_column": "..."   // optional
  },
  "insight": "One sentence explaining the key finding.",
  "confidence": 0.85,
  "followups": ["q1", "q2", "q3"]
}"""


def _columns_block(schema_info: dict[str, Any]) -> str:
    lines = []
    for col in schema_info.get("columns", []):
        lines.append(f"  - {col['name']} ({col['type']})")
    return "\n".join(lines) or "  (no columns)"


def _sample_rows_md(sample_rows: list[dict[str, Any]]) -> str:
    if not sample_rows:
        return "  (no sample rows)"
    cols = list(sample_rows[0].keys())
    header = "| " + " | ".join(cols) + " |"
    sep = "| " + " | ".join(["---"] * len(cols)) + " |"
    rows = []
    for r in sample_rows[:3]:
        rows.append("| " + " | ".join(str(r.get(c, "")) for c in cols) + " |")
    return "\n".join([header, sep, *rows])


def build_nl_to_sql_request(
    *,
    question: str,
    schema_info: dict[str, Any],
    metrics_yaml: str,
    conversation_history: list[dict[str, Any]],
) -> LLMRequest:
    cacheable_prefix = f"""DATASET CONTEXT
Table: data
Columns:
{_columns_block(schema_info)}

SAMPLE DATA (first 3 rows):
{_sample_rows_md(schema_info.get("sample_rows", []))}

SEMANTIC LAYER:
{metrics_yaml}"""

    history_md = ""
    if conversation_history:
        last = conversation_history[-3:]
        history_md = "\n\nRECENT CONVERSATION:\n" + "\n".join(
            f"- {m.get('role','user')}: {m.get('content','')[:300]}" for m in last
        )

    user_prompt = f"QUESTION: {question}{history_md}"

    schema_for_provider = {
        "type": "object",
        "properties": {
            "sql": {"type": "string"},
            "chart_type": {"type": "string"},
            "chart_config": {"type": "object"},
            "insight": {"type": "string"},
            "confidence": {"type": "number"},
            "followups": {"type": "array", "items": {"type": "string"}},
        },
        "required": ["sql", "chart_type", "chart_config", "insight", "followups"],
    }
    return LLMRequest(
        system_prompt=NL_TO_SQL_SYSTEM,
        user_prompt=user_prompt,
        cacheable_prefix=cacheable_prefix,
        response_schema=schema_for_provider,
        max_tokens=1500,
        temperature=0.1,
    )


EDA_SUMMARY_SYSTEM = """You are a senior data analyst. Given an EDA report and KPIs,
write 2–3 short paragraphs (max 200 words) summarizing:
- What this dataset contains (domain, columns of interest)
- The most notable statistics / patterns
- Any data-quality concerns (high null %, outliers, type oddities)
- 2 actionable observations a user could explore next

Plain English, no markdown headers, no JSON."""


def build_eda_summary_request(
    *, dataset_name: str, eda_report: dict[str, Any], kpis: list[dict[str, Any]]
) -> LLMRequest:
    compact = {
        "row_count": eda_report.get("row_count"),
        "col_count": eda_report.get("col_count"),
        "columns": eda_report.get("columns", [])[:25],
        "kpis": kpis,
    }
    user_prompt = (
        f"Dataset: {dataset_name}\n\n"
        f"EDA JSON:\n{json.dumps(compact, default=str)[:6000]}"
    )
    return LLMRequest(
        system_prompt=EDA_SUMMARY_SYSTEM,
        user_prompt=user_prompt,
        max_tokens=600,
        temperature=0.4,
    )
