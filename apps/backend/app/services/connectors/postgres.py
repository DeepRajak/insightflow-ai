"""PostgreSQL connector — loads a table or query result into a Polars DataFrame."""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import polars as pl
import psycopg

logger = logging.getLogger(__name__)


def _build_dsn(cfg: dict[str, Any]) -> str:
    return (
        f"host={cfg['host']} port={cfg.get('port', 5432)} "
        f"dbname={cfg['database']} user={cfg['username']} password={cfg['password']} "
        f"connect_timeout=5"
    )


async def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Returns (ok, message). Does not raise."""
    def _test() -> tuple[bool, str]:
        try:
            with psycopg.connect(_build_dsn(cfg)) as conn:
                with conn.cursor() as cur:
                    cur.execute("SELECT 1")
                    cur.fetchone()
            return True, "Connection OK"
        except Exception as exc:
            return False, str(exc)
    return await asyncio.to_thread(_test)


async def list_tables(cfg: dict[str, Any], schema: str = "public") -> list[str]:
    def _list() -> list[str]:
        with psycopg.connect(_build_dsn(cfg)) as conn:
            with conn.cursor() as cur:
                cur.execute(
                    "SELECT tablename FROM pg_tables WHERE schemaname = %s ORDER BY tablename",
                    (schema,),
                )
                return [r[0] for r in cur.fetchall()]
    return await asyncio.to_thread(_list)


async def load_table(cfg: dict[str, Any], table: str, limit: int = 100_000) -> pl.DataFrame:
    """Load up to `limit` rows from a fully-qualified table name."""
    safe_table = table.replace('"', "")  # paranoia — caller picks from list_tables()
    query = f'SELECT * FROM "{safe_table}" LIMIT {limit}'

    def _load() -> pl.DataFrame:
        with psycopg.connect(_build_dsn(cfg)) as conn:
            with conn.cursor() as cur:
                cur.execute(query)
                cols = [d.name for d in cur.description] if cur.description else []
                rows = cur.fetchall()
        return pl.DataFrame(rows, schema=cols, orient="row") if cols else pl.DataFrame()
    return await asyncio.to_thread(_load)
