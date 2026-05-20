"""Public AI service facade — what API handlers call."""
from __future__ import annotations

import logging
import time
from typing import Any

from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User
from app.schemas.query import AIQueryResponse
from app.services import metrics_service, query_service
from app.services.ai import embedding_cache, prompts
from app.services.ai.router import complete_with_failover
from app.services.ai.sql_safety import enforce_limit, validate_sql

logger = logging.getLogger(__name__)


async def generate_eda_summary(
    *, dataset_name: str, eda_report: dict[str, Any], kpis: list[dict[str, Any]]
) -> str:
    req = prompts.build_eda_summary_request(
        dataset_name=dataset_name, eda_report=eda_report, kpis=kpis
    )
    try:
        resp = await complete_with_failover(req, kind="summary")
        return resp.text.strip()
    except Exception as exc:
        logger.warning("EDA summary failed: %s", exc)
        return (
            f"This dataset has {eda_report.get('row_count')} rows and "
            f"{eda_report.get('col_count')} columns. (AI summary unavailable — "
            f"check GOOGLE_GEMINI_API_KEY.)"
        )


async def run_ai_query(
    *,
    db: AsyncSession,
    user: User,
    dataset: Dataset,
    question: str,
    conversation_history: list[dict[str, Any]],
) -> AIQueryResponse:
    """Pipeline 2 from PRD §13 — cache → router → execute → persist."""

    # 1. Cache lookup (non-fatal — embeddings may be unavailable)
    cached = None
    try:
        cached = await embedding_cache.lookup(
            db, user_id=user.id, dataset_id=dataset.id, question=question
        )
    except Exception as exc:
        logger.warning("Embedding cache lookup failed (non-fatal): %s", exc)
    if cached and cached.result_data and cached.chart_config:
        logger.info("AI cache hit for question: %s", question[:60])
        return AIQueryResponse(
            query_id=cached.id,
            sql=cached.generated_sql or "",
            chart_type=(cached.chart_config or {}).get("chart_type", "table"),
            chart_config=cached.chart_config or {},
            insight=cached.ai_insight or "",
            followups=[],
            result_data=cached.result_data,
            confidence=cached.confidence,
            cache_hit=True,
            execution_ms=cached.execution_ms,
            provider=cached.provider,
        )

    # 2. Build prompt with metric layer injection
    metrics = await metrics_service.list_metrics(db, dataset.id)
    metrics_yaml = metrics_service.metrics_to_yaml(metrics)
    req = prompts.build_nl_to_sql_request(
        question=question,
        schema_info=dataset.schema_info or {},
        metrics_yaml=metrics_yaml,
        conversation_history=conversation_history,
    )

    # 3. LLM call with failover
    try:
        resp = await complete_with_failover(req, kind="nl_to_sql", question=question)
    except Exception as exc:
        logger.exception("AI call failed")
        raise HTTPException(503, f"AI provider unavailable: {exc}") from exc

    parsed = resp.parsed or {}
    sql = (parsed.get("sql") or "").strip()
    chart_type = parsed.get("chart_type", "table")
    chart_config = parsed.get("chart_config") or {}
    chart_config["chart_type"] = chart_type
    insight = parsed.get("insight", "")
    confidence = parsed.get("confidence")
    followups = parsed.get("followups", [])[:3]

    if not sql:
        raise HTTPException(
            502, "AI did not return a SQL query — try rephrasing your question."
        )

    # 4. Safety validate + enforce LIMIT
    ok, reason = validate_sql(sql)
    if not ok:
        raise HTTPException(400, f"AI produced unsafe SQL: {reason}")
    sql = enforce_limit(sql)

    # 5. Execute
    start = time.perf_counter()
    try:
        columns, rows, _ = await query_service.execute_sql(dataset, sql)
    except Exception as exc:
        logger.warning("SQL execution failed: %s", exc)
        raise HTTPException(400, f"Generated SQL failed to run: {exc}") from exc
    exec_ms = int((time.perf_counter() - start) * 1000)
    result_data = {"columns": columns, "rows": rows}

    # 6. Persist
    query = Query(
        dataset_id=dataset.id,
        user_id=user.id,
        type="ai",
        provider=resp.provider,
        input_text=question,
        generated_sql=sql,
        result_data=result_data,
        chart_config=chart_config,
        ai_insight=insight,
        confidence=confidence,
        cache_hit=False,
        execution_ms=exec_ms,
        tokens_in=resp.tokens_in,
        tokens_out=resp.tokens_out,
    )
    db.add(query)
    await db.commit()
    await db.refresh(query)

    # 7. Cache (best-effort — fully isolated session so any failure can't poison the response)
    try:
        from app.database.session import AsyncSessionLocal
        async with AsyncSessionLocal() as cache_db:
            await embedding_cache.store(
                cache_db, user_id=user.id, dataset_id=dataset.id,
                question=question, query_id=query.id,
            )
    except Exception as exc:
        logger.warning("Cache store skipped: %s", exc)

    return AIQueryResponse(
        query_id=query.id,
        sql=sql,
        chart_type=chart_type,
        chart_config=chart_config,
        insight=insight,
        followups=followups,
        result_data=result_data,
        confidence=confidence,
        cache_hit=False,
        execution_ms=exec_ms,
        provider=resp.provider,
    )
