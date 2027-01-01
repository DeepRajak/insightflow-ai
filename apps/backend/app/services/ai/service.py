"""Answer questions about a dataset, with a receipt.

The order matters. The model writes SQL, the SQL runs, and only then is the
answer written, from the rows that came back. Every figure in the answer is
looked up in those rows before anyone sees it.

Calls to a model: one to write the SQL (up to two more if it does not run), and one to
word the answer only when its shape is too rich for the rules in wording.py.
"""
from __future__ import annotations

import asyncio
import logging
import re
import uuid
from dataclasses import dataclass, field
from typing import Any
from weakref import WeakValueDictionary

from fastapi import HTTPException
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User
from app.schemas.query import AIQueryResponse, AskedQuestion
from app.services import metrics_service, privacy, query_service, stored_answers
from app.services.ai import answer_cache, budget, periods, prompts, wording
from app.services.ai.base import AIBusy
from app.services.ai.belongs import check_sentences
from app.services.ai.router import complete_with_failover
from app.services.ai.sql_safety import enforce_limit
from app.services.evidence import Claim, Table, check_text, tidy_figures, unsupported
from app.services.query_service import DataUnavailable, QueryError, QueryResult
from app.utils.text import plural

logger = logging.getLogger(__name__)

_WHY = re.compile(
    r"\b(why|what(?:'s| is| was)? (?:caus|driv|behind)\w*|what (?:happened|changed)|"
    r"reason for|explain (?:the|this|why)|root cause)\b",
    re.IGNORECASE,
)
_MAX_ATTEMPTS = 3


def _worth_defining(metric: Any) -> bool:
    """A dimension that is only a column's name repeats the list of columns."""
    return metric.kind != "dimension" or metric.expression.strip().strip('"') != metric.name


async def dataset_context(db: AsyncSession, dataset: Dataset, metrics: list[Any] | None = None) -> str:
    """The shared briefing every AI call about this dataset starts from.

    It also says whose daily allowance the calls count towards.
    """
    budget.charge_to(dataset.workspace_id)
    metrics = metrics if metrics is not None else await metrics_service.list_metrics(db, dataset.id)
    verified = await answer_cache.list_verified(db, dataset.id)
    marked = privacy.marked_columns(dataset)  # a definition or a checked query can be older than the table
    return prompts.dataset_context(
        schema_info=dataset.schema_info or {},
        eda_report=dataset.eda_report,
        # The filters in a definition or a checked query could spell out a private value. Counting a column is fine.
        metrics_yaml=metrics_service.metrics_to_yaml([
            m for m in metrics if _worth_defining(m) and not privacy.exposes(m.expression, marked)
        ]),
        notes=dataset.context_notes,
        verified=[(q.input_text or "", q.generated_sql or "") for q in verified
                  if q.generated_sql and not privacy.mentions(q.generated_sql, marked)],
        hidden=privacy.hidden_columns(dataset),
    )


_GREETING = re.compile(r"^\s*(?:welcome|hello|hi|hey|congratulations|great)\b[^.!?]*[.!?]\s+(?=\S)", re.IGNORECASE)


async def generate_eda_summary(
    *, dataset_name: str, eda_report: dict[str, Any], kpis: list[dict[str, Any]], warnings: list[str],
    hidden: list[str] | None = None,
) -> str:
    # Cleaning notes can quote the values they could not read.
    sent = [w for w in warnings if w.split(":")[0] not in (hidden or [])]
    req = prompts.build_eda_summary_request(
        dataset_name=dataset_name, eda_report=eda_report, kpis=kpis, warnings=sent, hidden=hidden
    )
    plain = (
        f"This dataset has {eda_report.get('row_count'):,} rows and "
        f"{eda_report.get('col_count')} columns."
    )
    if warnings:
        plain += " Worth knowing: " + " ".join(warnings[:2])
    try:
        text = (await complete_with_failover(req, kind="summary")).text.strip()
    except Exception as exc:
        logger.warning("Dataset summary unavailable, using the plain one: %s", exc)
        return plain
    facts = [Table(["value"], [[eda_report.get("row_count")], [eda_report.get("col_count")]], derive=False)]
    for col in eda_report.get("columns", []):
        numbers = [[v] for v in col.values() if isinstance(v, (int, float))]
        facts.append(Table([f"{col['name']}_pct"], numbers, derive=False))
        facts.append(Table(["count"], [[t["count"]] for t in col.get("top_values", [])], derive=False))
    facts.append(Table(["value"], [[k["value"]] for k in kpis if isinstance(k["value"], (int, float))], derive=False))
    quoted = " ".join(warnings)
    bad = [f for f in unsupported(check_text(text, facts)) if f not in quoted]
    if bad:
        logger.info("Dataset summary rejected, figures not in the profile: %s", bad)
        return plain
    return _GREETING.sub("", tidy_figures(text))


# ── Planning and running ──────────────────────────────────────────────


async def _plan_and_run(
    dataset: Dataset, question: str, context: str, history: list[dict[str, Any]]
) -> tuple[dict[str, Any], QueryResult | None, dict[str, Any]]:
    """Get SQL that runs, letting the model fix its own mistakes twice."""
    meta: dict[str, Any] = {"attempts": 0, "repairs": [], "tokens_in": 0, "tokens_out": 0, "provider": None}
    problem: str | None = None
    while meta["attempts"] < _MAX_ATTEMPTS:
        meta["attempts"] += 1
        resp = await complete_with_failover(
            prompts.build_plan_request(question=question, context=context, history=history, problem=problem),
            kind="plan",
        )
        meta["tokens_in"] += resp.tokens_in
        meta["tokens_out"] += resp.tokens_out
        meta["provider"] = resp.provider
        plan = resp.parsed or {}
        sql = (plan.get("sql") or "").strip().rstrip(";").strip()
        if not plan.get("can_answer", True) or not sql:
            return plan, None, meta
        plan["sql"] = sql
        try:
            result = await query_service.run_untrusted_sql(dataset, sql)
        except DataUnavailable:
            raise  # no other SQL would work either
        except QueryError as exc:
            problem = f"SQL: {sql}\nError: {exc}"
            meta["repairs"].append(str(exc).splitlines()[0][:200])
            continue
        if not result.rows and "where" in sql.lower() and "empty" not in meta:
            # Often a filter value spelled differently from the data. Ask once.
            meta["empty"] = True
            problem = (
                f"SQL: {sql}\nIt ran but returned no rows. If a filter value or date range does not "
                "match the listed values, fix it. If no rows is the correct answer, return the same SQL."
            )
            continue
        return plan, result, meta
    raise HTTPException(
        422,
        "I could not write a query that runs for this question. Try naming the column you mean, "
        f"or rephrase it. Last error: {meta['repairs'][-1] if meta['repairs'] else 'no rows matched'}",
    )


def _chart_config(plan: dict[str, Any], result: QueryResult) -> dict[str, Any]:
    """Keep the model's chart choice only where it fits the columns that came back."""
    columns = result.columns
    numeric = [
        c for i, c in enumerate(columns)
        if any(isinstance(r[i], (int, float)) and not isinstance(r[i], bool) for r in result.rows)
    ]
    other = [c for c in columns if c not in numeric]
    kind = plan.get("chart_type") if plan.get("chart_type") in prompts.CHART_TYPES else "table"
    x = plan.get("x_column") if plan.get("x_column") in columns else (other or columns or [""])[0]
    y = plan.get("y_column") if plan.get("y_column") in numeric else next((c for c in numeric if c != x), "")
    if len(result.rows) < 2 or (kind not in ("table", "histogram") and not y):
        kind = "table"
    color = plan.get("color_column") if plan.get("color_column") in columns else ""
    config = {"chart_type": kind, "x_column": x, "y_column": y, "title": plan.get("title") or ""}
    if color and color not in (x, y):
        config["color_column"] = color
    return config


# ── Writing the answer ────────────────────────────────────────────────


@dataclass
class Wording:
    text: str
    claims: list[Claim]  # the figures found in it
    written_by: str | None = "rules"  # or the name of the model
    rejected: list[str] = field(default_factory=list)  # figures the model made up, which nobody saw
    privacy: str | None = None  # what the model was shown, when some columns are private
    tokens_in: int = 0
    tokens_out: int = 0


_KEPT_FROM_AI = "This shows private columns, so the AI was not shown the result. The sentence was written by rules."


_AGGREGATE = re.compile(r"\b(?:sum|avg|median|min|max|count)\s*\(", re.IGNORECASE)


def _symbol(dataset: Dataset, sql: str) -> str:
    """The currency sign the file itself used, when the only figure is an amount from that column."""
    if re.search(r"/|\bover\b", sql, re.IGNORECASE) or len(_AGGREGATE.findall(sql)) != 1:
        return ""
    for column, sign in ((dataset.cleaning_report or {}).get("currency") or {}).items():
        amount = rf"\b(sum|avg|median|min|max)\s*\(\s*\"?{re.escape(column)}\"?\s*\)"
        if re.search(amount, sql, re.IGNORECASE):
            return sign
    return ""


def word_by_rules(
    dataset: Dataset, *, question: str, measure: str | None, sql: str, columns: list[str], rows: list[list[Any]],
    truncated: bool = False, covers: periods.Covers | None = None,
) -> wording.Written | None:
    return wording.compose(
        question=question, measure=measure, sql=sql, columns=columns, rows=rows, truncated=truncated,
        covers=covers and covers.days, when=covers.phrase if covers else "", symbol=_symbol(dataset, sql),
    )


def _plainly(
    dataset: Dataset, sql: str, config: dict[str, Any], result: QueryResult, covers: periods.Covers | None
) -> Wording:
    days = covers and covers.days
    text = wording.plain(config, result.columns, result.rows, sql=sql, truncated=result.truncated, covers=days)
    claims = check_text(text, [Table(result.columns, result.rows)])
    if part := periods.parts(sql, result.rows, days):
        text += f" {part.sentence(left_out=part.whole > 1 and len(result.rows) > 1)}"
    return Wording(text, claims, privacy=_private_note(dataset, sql, result))


def _private_note(dataset: Dataset, sql: str, result: QueryResult) -> str | None:
    shown = privacy.shows_private(sql, {"columns": result.columns}, privacy.hidden_columns(dataset))
    return _KEPT_FROM_AI if shown else None


async def _by_model(
    dataset: Dataset, *, question: str, sql: str, config: dict[str, Any], result: QueryResult, assumptions: list[str],
    covers: periods.Covers | None,
) -> Wording:
    """One call. What cannot be traced to the result is left out, and the plain sentence stands in for the rest.

    Half a month next to whole ones reads as the worst month, so the model is not shown it unless it was asked about.
    """
    plain = _plainly(dataset, sql, config, result, covers)
    safe = await privacy.for_model(dataset, sql, result)
    if safe.rows is None:
        plain.privacy = _KEPT_FROM_AI
        return plain
    plain.privacy = (
        "The AI saw stand-ins in place of private values. They were put back afterwards." if safe.real else None
    )
    part = periods.parts(sql, safe.rows, covers and covers.days)
    left_out = part is not None and part.whole > 1 and not part.asked_about(question)
    rows = part.rows_without(safe.rows) if part and left_out else safe.rows
    unsure = periods.period_column(sql, safe.rows) if not covers else None
    if privacy.mentions(sql, privacy.hidden_columns(dataset)):
        covers = None  # its dates can be a private value
    try:
        resp = await complete_with_failover(
            prompts.build_narrate_request(
                question=question, columns=result.columns, rows=rows, assumptions=assumptions, stand_ins=bool(safe.real),
                when=covers.phrase if covers else "", part=part.sentence(left_out=left_out) if part else "",
                unsure=unsure[1] if unsure else "",
            ),
            kind="narrate",
        )
    except Exception as exc:
        logger.warning("Answer writing unavailable, using the plain version: %s", exc)
        return plain
    plain.tokens_in, plain.tokens_out = resp.tokens_in, resp.tokens_out
    tables = [Table(result.columns, rows)]
    draft = wording.tidy_caption(resp.text, question)
    plain.rejected = unsupported(check_sentences(draft, tables))
    if plain.rejected:
        logger.info("Figures the result does not bear out were left out of an answer: %s", plain.rejected)
        draft = wording.keep_supported(draft, tables) or ""
    text = safe.restore(tidy_figures(draft))
    if not text:
        return plain
    if part:
        text += f" {part.sentence(left_out=left_out)}"
    return Wording(
        text, check_sentences(draft, tables), resp.provider, plain.rejected, plain.privacy, resp.tokens_in, resp.tokens_out
    )


# ── The receipt ───────────────────────────────────────────────────────


def build_receipt(
    *,
    dataset: Dataset,
    sql: str,
    result: QueryResult,
    meta: dict[str, Any],
    assumptions: list[str],
    verified: bool,
    covers: periods.Covers | None,
) -> dict[str, Any]:
    """What was checked about the query and the data. `_sign` adds the checks on the wording."""
    checks: list[dict[str, str]] = []

    def add(label: str, status: str, detail: str) -> None:
        checks.append({"label": label, "status": status, "detail": detail})

    if verified:
        add("Definition", "pass", "Uses a query someone on your team has verified.")
    if meta.get("repairs"):
        fixes = plural(len(meta["repairs"]), "correction")
        add("Query", "pass", f"Ran after {fixes}. First error: {meta['repairs'][0]}")
    else:
        add("Query", "pass", "Ran the first time, on the cleaned data.")

    if not result.rows:
        add("Rows", "warn", "No rows matched. Check the filters in the query.")
    elif result.truncated:
        add("Rows", "warn", f"Only the first {len(result.rows):,} rows are shown.")

    stats = {c["name"]: c for c in (dataset.eda_report or {}).get("columns", [])}
    used = [n for n in stats if re.search(rf"\b{re.escape(n)}\b", sql, re.IGNORECASE)]
    gaps = [(n, stats[n].get("null_pct") or 0) for n in used if (stats[n].get("null_pct") or 0) >= 5]
    for name, pct in gaps[:2]:
        add("Blanks", "warn", f"{name} is blank in {pct:.0f}% of rows. Those rows are left out of its totals.")
    notes = [w for w in (dataset.cleaning_report or {}).get("warnings", []) if w.split(":")[0] in used]
    for note in notes[:2]:
        add("Data", "warn", note)
    if assumptions and not verified:
        add("Assumptions", "note", " ".join(assumptions))
    part = periods.parts(sql, result.rows, covers and covers.days)
    return {
        "verified": verified,
        "checks": checks,
        "assumptions": assumptions,
        "attempts": meta["attempts"],
        "rows_returned": len(result.rows),
        "truncated": result.truncated,
        "rows_in_dataset": dataset.row_count,
        "data_loaded_at": dataset.last_refreshed.isoformat() if dataset.last_refreshed else None,
        "covers": covers.as_dict() if covers else None,
        # `value` is the cell as it stands in the result, so a chart can find it.
        "part_periods": part.as_list() if part else [],
    }


_ABOUT_THE_WORDING = ("Figures", "Wording", "Privacy")


def _sign(receipt: dict[str, Any], words: Wording) -> dict[str, Any]:
    """Add the checks on the wording, and grade the answer from all of them, not from how sure the model sounds."""
    checks = [c for c in receipt["checks"] if c["label"] not in _ABOUT_THE_WORDING]
    count = len(words.claims)
    if count:
        many = "Both" if count == 2 else f"All {count}"
        found = "The figure in the answer was" if count == 1 else f"{many} figures in the answer were"
        mine = [{"label": "Figures", "status": "pass", "detail": f"{found} found in the result."}]
    else:
        mine = [{"label": "Figures", "status": "pass", "detail": "The answer quotes no figures beyond the table."}]
    if words.rejected:
        what = "it was replaced with a plain statement" if words.written_by == "rules" else "those sentences were left out"
        # Said, but no doubt about the answer: what is left of it was found in the result.
        mine.append({
            "label": "Wording", "status": "note",
            "detail": f"The AI draft quoted figures that do not match the result ({', '.join(words.rejected[:3])}), so {what}.",
        })
    if words.privacy:
        mine.append({"label": "Privacy", "status": "note", "detail": words.privacy})
    before = next((i for i, c in enumerate(checks) if c["label"] not in ("Definition", "Query")), len(checks))
    checks[before:before] = mine
    warned = any(c["status"] == "warn" for c in checks)
    return {
        **receipt,
        "grade": "verified" if receipt.get("verified") and receipt["rows_returned"] else "review" if warned else "checked",
        "checks": checks,
        "claims": [c.as_dict() for c in words.claims],
        "written_by": words.written_by,
    }


# ── Questions ─────────────────────────────────────────────────────────

# Added to every query that has no limit of its own, and stored with it. Run again with it, a result
# that was cut off would look whole.
_OUR_LIMIT = re.compile(rf"\s+LIMIT {query_service.MAX_ROWS}$")

_KEPT_BACK = ("followups", "definitions", "verified", "suggest_investigation", "from_conversation")


def response_for(q: Query, *, cache_hit: bool = False, result_data: dict[str, Any] | None = None) -> AIQueryResponse:
    evidence = q.evidence or {}
    return AIQueryResponse(
        query_id=q.id,
        sql=q.generated_sql or "",
        chart_type=(q.chart_config or {}).get("chart_type", "table"),
        chart_config=q.chart_config or {},
        insight=q.ai_insight or "",
        followups=evidence.get("followups", []),
        result_data=result_data if result_data is not None else _as_asked(q.result_data),
        cache_hit=cache_hit,
        execution_ms=q.execution_ms,
        provider=q.provider,
        evidence={k: v for k, v in evidence.items() if k not in _KEPT_BACK},
        is_verified=q.verified_at is not None,
        suggest_investigation=bool(evidence.get("suggest_investigation")),
    )


def _as_asked(stored: dict[str, Any] | None) -> dict[str, Any]:
    """The result the sentence was written from. A dashboard keeps its newer one beside it."""
    stored = stored or {}
    return {
        "columns": stored.get("columns", []), "rows": stored.get("rows", []), "truncated": bool(stored.get("truncated")),
    }


async def _load_first(dataset: Dataset) -> None:
    """Have the rows ready by the time the SQL is written, instead of starting then."""
    load = asyncio.create_task(query_service.get_or_load_duckdb(dataset))
    if getattr(dataset, "clean_path", None):
        load.add_done_callback(lambda t: t.cancelled() or t.exception())  # the query reports it
        return
    # Older datasets are analysed again here, which also decides what is private.
    await load


async def run_ai_query(
    *,
    db: AsyncSession,
    user: User,
    dataset: Dataset,
    question: str,
    conversation_history: list[dict[str, Any]],
    staged: bool = False,
) -> AIQueryResponse:
    """`staged` returns as soon as the SQL has run, with a plain sentence for now, if a model has to word the answer.

    `evidence.wording` is then "pending", and `finish_wording` does the rest. Raises DataUnavailable
    when the rows cannot be loaded.
    """
    question = question.strip()
    in_conversation = bool(conversation_history)
    metrics = await metrics_service.list_metrics(db, dataset.id)
    definitions = answer_cache.definitions_key(metrics, dataset.context_notes)
    trusted = await answer_cache.find_verified(db, dataset.id, question, definitions)

    # A follow-up such as "and by region?" means something different every time.
    if not trusted and not in_conversation:
        recent = await answer_cache.find_recent(db, dataset, question, definitions)
        if recent and "rows" in (recent.result_data or {}):  # see stored_answers.py
            recent = await _worded(db, dataset, recent)
            return response_for(await _as_asked_by(db, user, recent, dataset.workspace_id), cache_hit=True)

    budget.charge_to(dataset.workspace_id)
    await db.commit()  # a checked answer goes straight to the query and the wording, so hand the connection back here
    await _load_first(dataset)
    meta: dict[str, Any]
    if trusted and trusted.generated_sql:
        meta = {"attempts": 1, "repairs": [], "tokens_in": 0, "tokens_out": 0, "provider": "verified"}
        checked_sql = _OUR_LIMIT.sub("", trusted.generated_sql)
        try:
            result: QueryResult | None = await query_service.run_untrusted_sql(dataset, checked_sql)
        except DataUnavailable:
            raise
        except QueryError:
            trusted, result = None, None  # the data changed shape since it was verified
        else:
            plan = {**(trusted.chart_config or {}), "sql": checked_sql, "assumptions": [],
                    "followups": (trusted.evidence or {}).get("followups", []),
                    "measure": (trusted.evidence or {}).get("measure")}
    if not trusted:
        if not await budget.has_budget(db, dataset.workspace_id):
            raise HTTPException(429, budget.USED_UP)
        context = await dataset_context(db, dataset, metrics)
        if conversation_history and (privacy.marked_columns(dataset) or await privacy.private_columns(dataset)):
            # Earlier answers may name private values. The person's own questions are enough to follow on.
            conversation_history = [m for m in conversation_history if m.get("role") == "user"]
        try:
            await db.commit()  # hand the connection back while the model thinks
            plan, result, meta = await _plan_and_run(dataset, question, context, conversation_history)
        except (HTTPException, DataUnavailable):
            raise
        except budget.UsedUp as exc:
            raise HTTPException(429, str(exc)) from exc
        except AIBusy as exc:
            raise HTTPException(503, str(exc), headers={"Retry-After": "60"}) from exc
        except Exception as exc:
            logger.exception("AI planning failed")
            raise HTTPException(
                503, "The AI provider is not responding. Try again in a minute, or use the SQL tab."
            ) from exc

    suggest = bool(_WHY.search(question)) and bool(
        [c for c in (dataset.schema_info or {}).get("columns", []) if c.get("type") == "datetime"]
    )
    assumptions = [a.strip() for a in plan.get("assumptions", []) if a.strip()][:3]
    if result is None:
        words = Wording(plan.get("reason") or "This dataset does not hold what is needed to answer that.", [])
        sql, config, data = "", {"chart_type": "table"}, {"columns": [], "rows": []}
        receipt: dict[str, Any] = {
            "grade": "unanswered", "checks": [], "claims": [], "assumptions": [],
            "attempts": meta["attempts"], "written_by": meta["provider"],
        }
    else:
        sql = enforce_limit(plan["sql"], query_service.MAX_ROWS)
        config = _chart_config(plan, result)
        covers = await periods.covered(dataset, plan["sql"])
        receipt = build_receipt(
            dataset=dataset, sql=plan["sql"], result=result, meta=meta, assumptions=assumptions,
            verified=trusted is not None, covers=covers,
        )
        by_rules = word_by_rules(
            dataset, question=question, measure=plan.get("measure"), sql=plan["sql"],
            columns=result.columns, rows=result.rows, truncated=result.truncated, covers=covers,
        )
        if by_rules:
            words = Wording(by_rules.text, by_rules.claims, privacy=_private_note(dataset, sql, result))
        elif staged or not result.rows:
            words = _plainly(dataset, plan["sql"], config, result, covers)
            if result.rows:
                receipt["wording"] = "pending"
        else:
            words = await _by_model(
                dataset, question=question, sql=plan["sql"], config=config, result=result, assumptions=assumptions,
                covers=covers,
            )
        receipt = _sign(receipt, words)
        data = result.to_store()
    receipt["measure"] = plan.get("measure")
    receipt["followups"] = [f.strip() for f in plan.get("followups", []) if f.strip()][:3]
    receipt["suggest_investigation"] = suggest
    receipt["from_conversation"] = in_conversation
    receipt["definitions"] = definitions

    query = Query(
        dataset_id=dataset.id,
        user_id=user.id,
        type="ai",
        provider=(meta["provider"] or "")[:30] or None,
        input_text=question,
        generated_sql=sql or None,
        result_data=data,
        chart_config=config,
        ai_insight=words.text,
        evidence=receipt,
        cache_hit=False,
        execution_ms=result.elapsed_ms if result else None,
        tokens_in=meta["tokens_in"] + words.tokens_in,
        tokens_out=meta["tokens_out"] + words.tokens_out,
    )
    db.add(query)
    await db.commit()
    await stored_answers.forget_old_rows(db, dataset.workspace_id)
    return response_for(query)


async def _as_asked_by(db: AsyncSession, user: User, q: Query, workspace_id: uuid.UUID) -> Query:
    """A reused answer, kept among this person's own questions as well."""
    if q.user_id == user.id:
        return q
    mine = Query(
        dataset_id=q.dataset_id, user_id=user.id, type="ai", provider=q.provider, input_text=q.input_text,
        generated_sql=q.generated_sql, result_data=_as_asked(q.result_data), chart_config=q.chart_config,
        ai_insight=q.ai_insight, evidence=q.evidence, cache_hit=True, execution_ms=q.execution_ms,
    )
    db.add(mine)
    await db.commit()
    await stored_answers.forget_old_rows(db, workspace_id)
    return mine


# Two requests for the same answer, such as a page that was reloaded, must not pay for it twice.
_writing: WeakValueDictionary[uuid.UUID, asyncio.Lock] = WeakValueDictionary()


async def _worded(db: AsyncSession, dataset: Dataset, q: Query) -> Query:
    """Finish an answer whose wording was put off. Does nothing when it is done."""
    if (q.evidence or {}).get("wording") != "pending":
        return q
    lock = _writing.setdefault(q.id, asyncio.Lock())
    await db.commit()  # not one connection for everyone who waits here
    async with lock:
        await db.refresh(q)
        receipt = dict(q.evidence or {})
        if receipt.pop("wording", None) != "pending":
            return q
        if "rows" not in (q.result_data or {}):  # an old answer: the plain sentence is the final one
            q.evidence = receipt
            await db.commit()
            return q
        budget.charge_to(dataset.workspace_id)
        stored = _as_asked(q.result_data)
        sql = _OUR_LIMIT.sub("", q.generated_sql or "")
        await db.commit()  # hand the connection back while the model thinks
        words = await _by_model(
            dataset, question=q.input_text or "", sql=sql, config=q.chart_config or {},
            result=QueryResult(stored["columns"], stored["rows"], q.execution_ms or 0, stored["truncated"]),
            assumptions=receipt.get("assumptions", []), covers=periods.Covers.from_dict(receipt.get("covers")),
        )
        q.evidence, q.ai_insight = _sign(receipt, words), words.text
        q.tokens_in, q.tokens_out = (q.tokens_in or 0) + words.tokens_in, (q.tokens_out or 0) + words.tokens_out
        await db.commit()
    return q


async def finish_wording(db: AsyncSession, dataset: Dataset, query_id: uuid.UUID) -> AIQueryResponse:
    return response_for(await _worded(db, dataset, await answer_cache.with_rows(db, query_id)))


_SMALL = 200


async def my_questions(db: AsyncSession, user: User, dataset: Dataset) -> list[AskedQuestion]:
    """The person's own latest questions with their answers, so that a chat survives a reload.

    A long result is left out. The page can run its SQL again when someone wants to see it.
    """
    asked = await answer_cache.asked_by(db, user.id, dataset.id)
    small = [q.id for q in asked if ((q.evidence or {}).get("rows_returned") or 0) <= _SMALL]
    rows = await db.execute(select(Query.id, Query.result_data).where(Query.id.in_(small)))
    results = {id_: _as_asked(stored) for id_, stored in rows if "rows" in (stored or {})}
    left_out = {"columns": [], "rows": [], "left_out": True}
    return [
        AskedQuestion(
            **response_for(q, result_data=results.get(q.id, left_out)).model_dump(),
            question=q.input_text or "", asked_at=q.created_at,
        )
        for q in asked
    ]
