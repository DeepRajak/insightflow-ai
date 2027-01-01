"""Hide a change in a made-up shop and see whether the investigation finds it.

The accuracy page and its live test both use this, so what a visitor tries is the same
thing that was measured. The engine is given the rows and nothing else.
"""
from __future__ import annotations

import asyncio
import itertools
import uuid
from datetime import date
from types import SimpleNamespace
from typing import Any

import duckdb
import polars as pl

from app.services import eda_service, etl_service, query_service, sample_data
from app.services.investigation.engine import Investigator
from app.services.investigation.story import plain_story
from app.services.profile import Profile, build_profile
from app.services.sample_data import PRODUCTS, REGIONS, Change

CLAIMS = ("solid", "caution")

_profile: Profile | None = None


def _describe(df: pl.DataFrame) -> Profile:
    return build_profile(SimpleNamespace(
        id=uuid.uuid4(), eda_report=eda_service.compute_eda(df), schema_info=etl_service.infer_schema(df),
        row_count=len(df), cleaning_report={},
    ))


def _shop_profile(df: pl.DataFrame) -> Profile:
    """Every generated shop has the same columns, so they are described once."""
    global _profile
    if _profile is None:
        _profile = _describe(df)
    return _profile


def _prepare(df: pl.DataFrame, shop: bool) -> tuple[duckdb.DuckDBPyConnection, Profile]:
    return query_service.open_sandbox(df), _shop_profile(df) if shop else _describe(df)


async def investigate(today: date, change: Change | None, *, seed: int, noise: float = 0.14) -> dict[str, Any]:
    return await look_into(await asyncio.to_thread(sample_data.build, today, change=change, seed=seed, noise=noise))


async def look_into(df: pl.DataFrame, *, shop: bool = True) -> dict[str, Any]:
    """Investigate any table the way an uploaded file is. `shop` is for the generated ones."""
    conn, profile = await asyncio.to_thread(_prepare, df, shop)

    async def run(sql: str) -> query_service.QueryResult:
        # Closing a database while one of its cursors is open has crashed the whole process.
        cursor = conn.cursor()
        try:
            columns, rows = await asyncio.to_thread(query_service._run, cursor, sql, None, query_service.MAX_ROWS)
        finally:
            cursor.close()
        return query_service.QueryResult(columns, [[etl_service._json_safe(v) for v in r] for r in rows], 0)

    try:
        inv = Investigator(run, profile)
        scope, partial = await inv.resolve_scope()
        result = await inv.investigate(scope, partial)
    finally:
        conn.close()
    result["story"] = plain_story(result)
    return result


def weight(change: Change) -> float:
    """The share of the shop's usual sales that the change adds or removes."""
    def size(region: str, product: str) -> float:
        price, usual = PRODUCTS[product]
        return REGIONS[region] * price * usual

    cells = list(itertools.product(REGIONS, PRODUCTS))
    touched = sum(size(*c) for c in cells if change.touches(*c))
    return touched / sum(size(*c) for c in cells) * abs(change.times - 1)


def outcome(result: dict[str, Any], change: Change | None) -> str:
    """How the engine did, given what was really hidden.

    With a change: found, partly (right place, but not all of it, or more than it), doubted
    (looked in the right place and called it possible noise), missed (said nothing stood out),
    wrong (confidently named somewhere else).
    Without one: quiet, or false_alarm.
    """
    claimed = result["verdict"] in CLAIMS
    if change is None:
        return "false_alarm" if claimed else "quiet"
    truth = {("region", change.region), ("product", change.product)} - {("region", None), ("product", None)}
    named = {(p["dimension"], p["segment"]) for p in result["path"]}
    if not truth & named:
        return "wrong" if claimed else "missed"
    if not claimed:
        return "doubted"
    return "found" if named == truth else "partly"
