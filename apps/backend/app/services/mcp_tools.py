"""The tools an AI assistant can call over MCP. Results are kept small and carry their evidence."""
from __future__ import annotations

import uuid
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field
from datetime import UTC, date, datetime
from typing import Any

from fastapi import HTTPException
from sqlalchemy import func, inspect, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.dataset import Dataset
from app.models.document import DocumentCheck
from app.models.investigation import Investigation
from app.models.user import User, Workspace
from app.schemas.query import AIQueryResponse
from app.services import brief_service, metrics_service, privacy, query_service
from app.services.ai import budget, periods, wording
from app.services.ai import service as ai_service
from app.services.documents import checker, reader
from app.services.documents import service as documents
from app.services.investigation import service as investigations
from app.services.investigation.engine import CannotInvestigate

Handler = Callable[[AsyncSession, User, Workspace, dict[str, Any]], Awaitable[dict[str, Any]]]
_MAX_ROWS = 100
_MAX_CHECKED_CHARS = 4000
_MAX_QUESTION_CHARS = 2000
_OUR_FAULT = "Something went wrong on our side. Try again."
_MAX_SQL_CHARS = 20_000  # as on the SQL page


class ToolError(Exception):
    """A problem the calling model can act on."""


@dataclass
class Tool:
    name: str
    title: str
    description: str
    handler: Handler
    properties: dict[str, Any] = field(default_factory=dict)
    required: list[str] = field(default_factory=list)
    read_only: bool = True

    def describe(self) -> dict[str, Any]:
        return {
            "name": self.name,
            "title": self.title,
            "description": self.description,
            "inputSchema": {
                "type": "object", "properties": self.properties,
                "required": self.required, "additionalProperties": False,
            },
            "annotations": {"readOnlyHint": self.read_only, "openWorldHint": False},
        }

    async def run(self, db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
        unknown = set(args) - set(self.properties)
        missing = [r for r in self.required if not args.get(r)]
        if unknown or missing:
            raise ToolError(
                f"{self.name} takes {', '.join(self.properties) or 'no arguments'}. "
                + (f"Missing: {', '.join(missing)}. " if missing else "")
                + (f"Unknown: {', '.join(sorted(unknown))}." if unknown else "")
            )
        for name, value in args.items():
            allowed = self.properties[name].get("enum")
            if not isinstance(value, str):
                raise ToolError(f"{name} must be a string.")
            if allowed and value not in allowed:
                raise ToolError(f"{name} must be one of: {', '.join(allowed)}.")
        return await self.handler(db, user, ws, args)


async def _dataset(db: AsyncSession, ws: Workspace, args: dict[str, Any]) -> Dataset:
    try:
        ds = await db.get(Dataset, uuid.UUID(str(args["dataset_id"])))
    except ValueError:
        ds = None
    if not ds or ds.workspace_id != ws.id:
        raise ToolError("No dataset with that id. Call list_datasets to see the ids.")
    if ds.eda_status == "failed":
        raise ToolError("This dataset could not be read. A person can see why under Data in InsightFlow.")
    if ds.eda_status != "done":
        raise ToolError("This dataset is still being read. Try again in a minute.")
    await db.commit()  # hands the connection back while the query runs or the model answers
    return ds


def _loaded(ds: Dataset) -> str | None:
    """When the rows were last read from their source. A figure is only as current as this."""
    return ds.last_refreshed.isoformat() if ds.last_refreshed else None


async def _must_have_room(db: AsyncSession, ws: Workspace, service: Any, kind: Any, name: str) -> None:
    """The same limit as on the site. They run one at a time."""
    waiting = await db.scalar(
        select(func.count(kind.id)).where(
            kind.workspace_id == ws.id, kind.status.in_(service.UNFINISHED), service.not_abandoned()
        )
    )
    if waiting >= service.MAX_OPEN:
        raise ToolError(f"{waiting} {name} are already waiting in this workspace. Try again when one of them is done.")


async def _list_datasets(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    rows = await db.execute(
        select(Dataset).where(Dataset.workspace_id == ws.id).order_by(Dataset.created_at.desc()).limit(100)
    )
    return {
        "datasets": [
            {
                "id": str(d.id), "name": d.name, "source": d.source_type, "status": d.eda_status,
                "rows": d.row_count,
                "data_loaded_at": _loaded(d),
            }
            for d in rows.scalars()
        ]
    }


async def _describe(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    ds = await _dataset(db, ws, args)
    metrics = await metrics_service.list_metrics(db, ds.id)
    hidden = privacy.hidden_columns(ds)
    shape = ("name", "type", "null_pct", "unique_count")
    keep = (*shape, "min", "max", "date_min", "date_max")
    return {
        "name": ds.name, "rows": ds.row_count, "data_loaded_at": _loaded(ds), "summary": ds.ai_summary,
        "sql_table": "data",
        "columns": [
            {k: c[k] for k in shape if k in c} | {"private": True} if c["name"] in hidden else
            {k: c[k] for k in keep if k in c} | (
                {"examples": [v["value"] for v in c["top_values"][:5]]} if c.get("top_values") else {}
            )
            for c in (ds.eda_report or {}).get("columns", [])
        ],
        "definitions": [
            {"kind": m.kind, "name": m.name, "expression": m.expression, "description": m.description}
            for m in metrics if not privacy.exposes(m.expression, privacy.marked_columns(ds))
        ],
        "business_rules": ds.context_notes,
        "data_warnings": (ds.cleaning_report or {}).get("warnings", []),
        **({"private_columns": _PRIVATE_NOTE} if hidden else {}),
    }


_PRIVATE_NOTE = (
    "Some columns are private. Their values come back as stand-ins such as PRIVATE_AA_AAAAB: equal values "
    "share one, so counting, grouping and joining still work. A person can see the real values in InsightFlow."
)


async def _without_private(ds: Dataset, question: str, answer: AIQueryResponse) -> tuple[str, list[list[Any]]]:
    """An answer made for a person, turned into one an assistant may read."""
    data, evidence, text = answer.result_data, answer.evidence or {}, answer.insight
    result = query_service.QueryResult(data["columns"], data["rows"], 0, data["truncated"])
    safe = await privacy.for_model(ds, answer.sql, result)
    if safe.rows is None:
        return "The answer depends on private columns, so it can only be read in InsightFlow.", []
    if safe.real and evidence.get("written_by") == "rules":
        # Written again from the stand-ins, so no value has to be found and replaced.
        hidden = privacy.hidden_columns(ds)
        dates = [c["name"] for c in (ds.eda_report or {}).get("columns", []) if c.get("date_min") and c["name"] in hidden]
        # The first and last day of a private column are private values themselves.
        kept = None if privacy.mentions(answer.sql, dates) else evidence.get("covers")
        covers = periods.Covers.from_dict(kept)
        again = ai_service.word_by_rules(
            ds, question=question, measure=evidence.get("measure"), sql=answer.sql,
            columns=result.columns, rows=safe.rows, truncated=result.truncated, covers=covers,
        )
        if again:
            return again.text, safe.rows
        return wording.plain(
            answer.chart_config, result.columns, safe.rows, sql=answer.sql, truncated=result.truncated,
            covers=covers and covers.days,
        ), safe.rows
    for stand_in, value in sorted(safe.real.items(), key=lambda kv: -len(kv[1])):
        text = text.replace(value, stand_in)
    return text, safe.rows


async def _ask(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    ds = await _dataset(db, ws, args)
    question = args["question"].strip()
    if not 0 < len(question) <= _MAX_QUESTION_CHARS:
        raise ToolError(f"Send a question of at most {_MAX_QUESTION_CHARS:,} characters.")
    text, rows, note = "", [], None
    try:
        answer = await ai_service.run_ai_query(
            db=db, user=user, dataset=ds, question=question, conversation_history=[]
        )
        text, rows = answer.insight, answer.result_data["rows"]
        if rows and (privacy.marked_columns(ds) or await privacy.private_columns(ds)):
            text, rows = await _without_private(ds, question, answer)
            note = _PRIVATE_NOTE
    except HTTPException as exc:
        raise ToolError(str(exc.detail)) from exc
    except query_service.DataUnavailable as exc:
        raise ToolError(str(exc)) from exc
    evidence = answer.evidence or {}
    return {
        "answer": text,
        "grade": evidence.get("grade"),
        "checks": evidence.get("checks", []),
        "assumptions": evidence.get("assumptions", []),
        "data_loaded_at": evidence.get("data_loaded_at"),
        "sql": answer.sql,
        "columns": answer.result_data["columns"],
        "rows": rows[:_MAX_ROWS],
        "rows_returned": len(answer.result_data["rows"]),
        **({"private_columns": note} if note else {}),
    }


async def _run_sql(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    ds = await _dataset(db, ws, args)
    if len(args["sql"]) > _MAX_SQL_CHARS:
        raise ToolError(f"Send a query of at most {_MAX_SQL_CHARS:,} characters.")
    try:
        res = await privacy.run_on_copy(ds, args["sql"], max_rows=_MAX_ROWS)
    except query_service.QueryError as exc:
        raise ToolError(str(exc)) from exc  # it ran where there is no private value to quote
    return {
        "columns": res.columns, "rows": res.rows, "truncated": res.truncated, "elapsed_ms": res.elapsed_ms,
        "data_loaded_at": _loaded(ds),
    }


async def _close(db: AsyncSession, row: Investigation | DocumentCheck, why: str) -> None:
    """A run that failed. One left open would count towards the limit."""
    kind, row_id = type(row), inspect(row).identity[0]
    await db.rollback()
    await db.execute(
        update(kind).where(kind.id == row_id)
        .values(status="failed", error=why[:500], completed_at=datetime.now(UTC))
        .execution_options(synchronize_session=False)
    )
    await db.commit()


async def _investigate(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    ds = await _dataset(db, ws, args)
    params = {k: args[k] for k in ("question", "metric", "grain", "period", "compare_to") if args.get(k)}
    if "period" in params:
        try:
            date.fromisoformat(params["period"])
        except ValueError as exc:
            raise ToolError("period must be a date such as 2026-03-01") from exc
    await _must_have_room(db, ws, investigations, Investigation, "investigations")
    row = Investigation(
        workspace_id=ws.id, dataset_id=ds.id, user_id=user.id, params=params, steps=[],
        title=(params.get("question") or f"What changed in {ds.name}?")[:500], status="queued",
    )
    db.add(row)
    await db.commit()
    try:
        await investigations.run_investigation(db, row)
    except (CannotInvestigate, query_service.QueryError) as exc:
        await _close(db, row, str(exc))
        raise ToolError(str(exc)) from exc
    except Exception:
        await _close(db, row, _OUR_FAULT)
        raise
    result = row.result or {}
    story = result["story"]
    return {
        "headline": story["headline"],
        "verdict": result["verdict"],
        "findings": story["paragraphs"],
        "next_steps": story["next_steps"],
        "change": {k: v for k, v in result["headline"].items() if k != "evidence"},
        "period": result["scope"]["current"], "compared_with": result["scope"]["baseline"],
        "data_loaded_at": _loaded(ds),
        "where": result["path"],
        "checks": [
            # Older results do not say which checks could have lowered the grade, or which queries were used.
            {k: c[k] for k in ("title", "status", "detail", "can_lower") if k in c} for c in result["checks"]
        ],
        "evidence": [{k: e[k] for k in ("id", "title", "sql", "used") if k in e} for e in result["evidence"]],
        "url": f"{settings.FRONTEND_URL.rstrip('/')}/investigations/{row.id}",
    }


async def _check_figures(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    ds = await _dataset(db, ws, args)
    text = reader.tidy(args["text"])
    if len(text) > _MAX_CHECKED_CHARS:
        raise ToolError(f"Send at most {_MAX_CHECKED_CHARS:,} characters at a time.")
    if not documents.has_figures(text):
        raise ToolError(documents.NO_FIGURES)
    if not await budget.has_budget(db, ws.id):
        raise ToolError(budget.USED_UP)
    await _must_have_room(db, ws, documents, DocumentCheck, "checks")
    row = DocumentCheck(
        workspace_id=ws.id, dataset_id=ds.id, user_id=user.id, title=documents.title_for(text),
        status="queued", body=text, result={},
    )
    db.add(row)
    await db.commit()
    try:
        await documents.run(db, row)
    except checker.CheckerUnavailable as exc:
        await _close(db, row, "The AI provider did not answer.")
        raise ToolError("The model that reads the text is not answering. Try again in a minute.") from exc
    except query_service.DataUnavailable as exc:
        await _close(db, row, str(exc))
        raise ToolError(str(exc)) from exc
    except Exception:
        await _close(db, row, _OUR_FAULT)
        raise
    hidden = privacy.hidden_columns(ds)
    figures = []
    for f in row.result["figures"]:
        readings = f["readings"]
        if any(privacy.exposes(r["sql"], hidden) for r in readings):
            figures.append({"written": f["text"], "status": "unknown", "reason": "Rests on private columns."})
            continue
        figures.append({
            "written": f["text"], "sentence": f["sentence"], "status": f["status"], "reason": f.get("reason"),
            "read_as": [{"meaning": r["meaning"], "data_says": r["value"], "sql": r["sql"]} for r in readings],
        })
    return {
        "counts": row.result["counts"], "figures": figures, "data_loaded_at": row.result.get("data_loaded_at"),
        "url": f"{settings.FRONTEND_URL.rstrip('/')}/documents/{row.id}",
    }


async def _brief(db: AsyncSession, user: User, ws: Workspace, args: dict[str, Any]) -> dict[str, Any]:
    brief = await brief_service.build_brief(db, ws.id)
    lead = [brief["lead"]] if brief["lead"] else []
    return {
        "findings": [
            {k: s[k] for k in ("text", "severity", "kind", "dataset_id", "dataset_name", "created_at")}
            for s in lead + brief["stories"]
        ],
        "more_findings": brief["more_findings"],  # how many did not fit
        "measures": [
            {
                "dataset": p["dataset_name"], "measure": m["label"], "period": p["period"]["label"],
                "current": m["current"], "previous": m["previous"], "change_pct": m["change_pct"],
                "data_loaded_at": p["loaded_at"],
            }
            for p in brief["pulse"] for m in p["metrics"]
        ],
        "goals": [
            {"measure": g["progress"].get("metric_label"), "dataset": g["dataset_name"], "target": g["target"],
             "each": g["grain"], "so_far": g["progress"].get("so_far"), "status": g["progress"]["status"],
             "note": g["progress"].get("note")}
            for g in brief["goals"] if g["progress"]
        ],
        "needs_attention": brief["attention"],
        # Their figures above are from the last load that worked, see data_loaded_at.
        "stopped_sources": [
            {"dataset_id": s["id"], "dataset_name": s["name"], "problem": s["error"]} for s in brief["sources"]
        ],
    }


_DATASET_ID = {"type": "string", "description": "Dataset id from list_datasets"}

TOOLS: dict[str, Tool] = {
    t.name: t
    for t in [
        Tool("get_brief", "Get the brief",
             "What changed across all datasets: findings, main measures, data problems and sources that stopped "
             "loading. A good first call.",
             _brief),
        Tool("list_datasets", "List datasets", "Every dataset in the workspace, with its id and status.",
             _list_datasets),
        Tool("describe_dataset", "Describe a dataset",
             "Columns, measures, business rules and known data problems. Read this before writing SQL.",
             _describe, {"dataset_id": _DATASET_ID}, ["dataset_id"]),
        Tool("ask_dataset", "Ask a question",
             "Answer a plain-language question. Returns the answer, a grade worked out from checks, "
             "the SQL, the rows and when the data was loaded.",
             _ask, {"dataset_id": _DATASET_ID, "question": {"type": "string"}}, ["dataset_id", "question"]),
        Tool("run_sql", "Run SQL",
             f"Run one read-only DuckDB SELECT on the table named data. Returns up to {_MAX_ROWS} rows.",
             _run_sql, {"dataset_id": _DATASET_ID, "sql": {"type": "string"}}, ["dataset_id", "sql"]),
        Tool("investigate_change", "Investigate a change",
             "Find where a change in a measure sits, drill into it, and test whether it holds up. "
             "Defaults to the latest full period against the one before. Takes up to a minute.",
             _investigate,
             {
                 "dataset_id": _DATASET_ID,
                 "question": {"type": "string", "description": "For example: why did revenue drop in March?"},
                 "metric": {"type": "string", "description": "A measure name from describe_dataset"},
                 "grain": {"type": "string", "enum": ["day", "week", "month"]},
                 "period": {"type": "string", "description": "Any date inside the period, YYYY-MM-DD"},
                 "compare_to": {"type": "string", "enum": ["previous", "year_ago"]},
             },
             ["dataset_id"], read_only=False),  # saves the investigation to the workspace
        Tool("check_figures", "Check the figures in a text",
             "Check every figure in a draft against a dataset before you send it. Each comes back as match, "
             "mismatch (with what the data says), depends (right under a second reading) or unknown. "
             "The figures are hidden from the model that writes the queries. Takes up to a minute.",
             _check_figures,
             {"dataset_id": _DATASET_ID, "text": {"type": "string", "description": "Up to 4,000 characters"}},
             ["dataset_id", "text"], read_only=False),
    ]
}
