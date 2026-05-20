"""REST API connector — fetches JSON, flattens to a DataFrame."""
from __future__ import annotations

import logging
from typing import Any

import httpx
import polars as pl

logger = logging.getLogger(__name__)

MAX_BYTES = 50 * 1024 * 1024  # 50MB cap


async def test_endpoint(cfg: dict[str, Any]) -> tuple[bool, str]:
    method = (cfg.get("method") or "GET").upper()
    url = cfg["url"]
    headers = cfg.get("headers") or {}
    if cfg.get("auth_token"):
        headers["Authorization"] = f"Bearer {cfg['auth_token']}"
    try:
        async with httpx.AsyncClient(timeout=10) as client:
            resp = await client.request(method, url, headers=headers)
        if resp.status_code >= 400:
            return False, f"HTTP {resp.status_code}: {resp.text[:200]}"
        try:
            resp.json()
        except Exception:
            return False, "Response is not valid JSON"
        return True, f"OK ({resp.status_code}, {len(resp.content)} bytes)"
    except Exception as exc:
        return False, str(exc)


async def load_payload(cfg: dict[str, Any]) -> pl.DataFrame:
    method = (cfg.get("method") or "GET").upper()
    url = cfg["url"]
    headers = cfg.get("headers") or {}
    if cfg.get("auth_token"):
        headers["Authorization"] = f"Bearer {cfg['auth_token']}"

    async with httpx.AsyncClient(timeout=30) as client:
        resp = await client.request(method, url, headers=headers)
    resp.raise_for_status()
    if len(resp.content) > MAX_BYTES:
        raise ValueError(f"Response exceeds {MAX_BYTES // (1024 * 1024)}MB cap")

    payload = resp.json()
    rows = _coerce_to_records(payload, cfg.get("records_path"))
    if not rows:
        raise ValueError("No records found in response — check `records_path` config")
    return pl.from_dicts(rows)


def _coerce_to_records(payload: Any, records_path: str | None) -> list[dict[str, Any]]:
    """Walks JSON looking for the records array.

    - If payload is a list[dict] → that's it.
    - If payload is a dict and records_path is provided (e.g. 'data.items') → walk to it.
    - If payload is a dict with a single list value → use that list.
    """
    if isinstance(payload, list) and payload and isinstance(payload[0], dict):
        return payload
    if isinstance(payload, dict):
        if records_path:
            cur: Any = payload
            for key in records_path.split("."):
                if not isinstance(cur, dict) or key not in cur:
                    return []
                cur = cur[key]
            return cur if isinstance(cur, list) else []
        # heuristic: find the first list-of-dicts value
        for value in payload.values():
            if isinstance(value, list) and value and isinstance(value[0], dict):
                return value
    return []
