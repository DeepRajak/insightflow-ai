"""Query execution — DuckDB for files, with connector path stubbed for warehouses."""
from __future__ import annotations

import logging
import time
import uuid
from typing import Any

import duckdb
import polars as pl
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User
from app.schemas.query import SQLQueryResponse
from app.services import etl_service
from app.services.ai.sql_safety import enforce_limit, validate_sql

logger = logging.getLogger(__name__)

# Module-level DuckDB connection cache, keyed by dataset_id.
# Evicted when dataset is deleted (best-effort — pool max 20).
_DUCKDB_CACHE: dict[str, duckdb.DuckDBPyConnection] = {}
_MAX_CACHE = 20


def _get_conn(dataset_id: str) -> duckdb.DuckDBPyConnection | None:
    return _DUCKDB_CACHE.get(dataset_id)


def _evict_oldest() -> None:
    if len(_DUCKDB_CACHE) >= _MAX_CACHE:
        first_key = next(iter(_DUCKDB_CACHE))
        try:
            _DUCKDB_CACHE.pop(first_key).close()
        except Exception:
            pass


async def get_or_load_duckdb(dataset: Dataset) -> duckdb.DuckDBPyConnection:
    key = str(dataset.id)
    conn = _get_conn(key)
    if conn is not None:
        return conn
    df: pl.DataFrame = await etl_service.load_universal(dataset)
    _evict_oldest()
    conn = duckdb.connect()
    conn.execute("SET memory_limit='1GB'")
    etl_service.register_in_duckdb(conn, df, "data")
    _DUCKDB_CACHE[key] = conn
    return conn


def evict_dataset(dataset_id: str) -> None:
    try:
        c = _DUCKDB_CACHE.pop(dataset_id, None)
        if c is not None:
            c.close()
    except Exception:
        pass


async def execute_sql(dataset: Dataset, sql: str) -> tuple[list[str], list[list[Any]], int]:
    safe_sql = enforce_limit(sql)
    conn = await get_or_load_duckdb(dataset)
    start = time.perf_counter()
    res = conn.execute(safe_sql)
    columns = [d[0] for d in res.description] if res.description else []
    rows = res.fetchall()
    elapsed = int((time.perf_counter() - start) * 1000)
    # Serialize datetimes / Decimals → JSON-safe
    out_rows: list[list[Any]] = []
    for row in rows:
        out_rows.append([_json_safe(v) for v in row])
    return columns, out_rows, elapsed


def _json_safe(v: Any) -> Any:
    import datetime
    import decimal

    if isinstance(v, (datetime.datetime, datetime.date)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    return v


async def run_user_sql(
    *,
    db: AsyncSession,
    user: User,
    dataset: Dataset,
    sql: str,
) -> SQLQueryResponse:
    ok, reason = validate_sql(sql)
    if not ok:
        from fastapi import HTTPException
        raise HTTPException(400, f"SQL rejected: {reason}")
    columns, rows, elapsed = await execute_sql(dataset, sql)
    query = Query(
        dataset_id=dataset.id,
        user_id=user.id,
        type="sql",
        provider=None,
        input_text=sql,
        generated_sql=sql,
        result_data={"columns": columns, "rows": rows},
        execution_ms=elapsed,
    )
    db.add(query)
    await db.commit()
    await db.refresh(query)
    return SQLQueryResponse(
        query_id=query.id,
        result_data={"columns": columns, "rows": rows},
        execution_ms=elapsed,
    )
