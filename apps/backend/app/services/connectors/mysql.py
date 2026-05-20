"""MySQL connector — mysql.connector is loaded lazily so the optional dep
doesn't crash boot when not installed (used only if a dataset has source_type='mysql').
"""
from __future__ import annotations

import asyncio
import logging
from typing import Any

import polars as pl

logger = logging.getLogger(__name__)


def _connect(cfg: dict[str, Any]):
    try:
        import mysql.connector  # noqa: WPS433 — intentional lazy import
    except ImportError as exc:
        raise RuntimeError(
            "MySQL connector is not installed. Run: pip install mysql-connector-python==9.1.0"
        ) from exc
    return mysql.connector.connect(
        host=cfg["host"],
        port=int(cfg.get("port", 3306)),
        database=cfg["database"],
        user=cfg["username"],
        password=cfg["password"],
        connection_timeout=5,
    )


async def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    def _test() -> tuple[bool, str]:
        try:
            conn = _connect(cfg)
            cur = conn.cursor()
            cur.execute("SELECT 1")
            cur.fetchone()
            cur.close()
            conn.close()
            return True, "Connection OK"
        except Exception as exc:
            return False, str(exc)
    return await asyncio.to_thread(_test)


async def list_tables(cfg: dict[str, Any]) -> list[str]:
    def _list() -> list[str]:
        conn = _connect(cfg)
        try:
            cur = conn.cursor()
            cur.execute("SHOW TABLES")
            return [r[0] for r in cur.fetchall()]
        finally:
            conn.close()
    return await asyncio.to_thread(_list)


async def load_table(cfg: dict[str, Any], table: str, limit: int = 100_000) -> pl.DataFrame:
    safe_table = table.replace("`", "")
    query = f"SELECT * FROM `{safe_table}` LIMIT {limit}"

    def _load() -> pl.DataFrame:
        conn = _connect(cfg)
        try:
            cur = conn.cursor()
            cur.execute(query)
            cols = [d[0] for d in cur.description] if cur.description else []
            rows = cur.fetchall()
            return pl.DataFrame(rows, schema=cols, orient="row") if cols else pl.DataFrame()
        finally:
            conn.close()
    return await asyncio.to_thread(_load)
