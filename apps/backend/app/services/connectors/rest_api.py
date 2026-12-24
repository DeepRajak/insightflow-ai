"""A web address that returns JSON or CSV, such as a Google Sheet published to the web."""
from __future__ import annotations

import asyncio
import codecs
import json
import re
import zlib
from typing import Any

import httpx
import polars as pl

from app.config import settings
from app.services import etl_service, file_limits
from app.services.connectors.errors import SAFE_TO_SHOW, SourceError, explained
from app.services.connectors.frames import to_column
from app.utils.heavy import heavy_work
from app.utils.net import ensure_public_url, public_client

_TIMEOUT = httpx.Timeout(20, connect=10)
_MOST_OBJECTS = 500_000  # each takes about 200 bytes once read, however short its text
_DEADLINE = 60  # for the whole answer: a server that sends a little at a time never hits the read timeout
_MOST_REDIRECTS = 3
_CSV_TYPES = ("text/csv", "application/csv", "text/comma-separated-values", "text/tab-separated-values")
_NEITHER = "The answer is neither JSON nor CSV. Use an address that returns one of these."
_PUBLISH = (
    "For a Google Sheet, open it, choose File, Share, Publish to web, then the sheet and CSV, "
    "and use the address it gives you."
)


async def test_endpoint(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Returns (ok, message). Does not raise."""
    try:
        frame = await load_payload(cfg)
    except SAFE_TO_SHOW as exc:
        return False, str(exc)
    return True, f"Connection OK. It returned {frame.height:,} rows and {frame.width:,} columns."


async def load_payload(cfg: dict[str, Any]) -> pl.DataFrame:
    """The records behind an address. It takes a turn at heavy work itself, so do not call it inside one."""
    body, content_type = await _download(cfg)
    async with heavy_work():
        return await asyncio.to_thread(
            explained, _read_answer, body, content_type, cfg.get("records_path"),
            failed="The answer could not be made into a table. Check the path to the records.",
        )


# ── Fetching ──────────────────────────────────────────────────────────


async def _download(cfg: dict[str, Any]) -> tuple[bytes, str]:
    """The answer and its content type. Google forwards a published sheet to another host, so redirects are followed."""
    method = (cfg.get("method") or "GET").upper()
    await ensure_public_url(cfg["url"])
    try:
        url = httpx.URL(cfg["url"])
        headers = httpx.Headers(cfg.get("headers") or {})
        if cfg.get("auth_token"):
            headers["Authorization"] = f"Bearer {cfg['auth_token']}"
        async with asyncio.timeout(_DEADLINE), public_client(_TIMEOUT) as client:
            for _ in range(_MOST_REDIRECTS + 1):
                headers["Accept-Encoding"] = "gzip"  # the one kind that _read unpacks
                async with client.stream(method, url, headers=headers) as res:
                    if method != "GET" or not res.has_redirect_location:
                        _check_status(res.status_code, url)
                        return await _read(res), res.headers.get("content-type", "")
                    onward = url.join(res.headers["location"])
                if url.scheme == "https" and onward.scheme == "http":
                    raise SourceError("That address forwards from https to plain http. Use an address that stays on https.")
                if not _same_host(url, onward):
                    headers = httpx.Headers()  # the token and the headers were given for the first host only
                await ensure_public_url(str(onward))
                url = onward
        raise SourceError(f"That address forwards too many times, as a page that asks for a sign-in does. {_PUBLISH}")
    except (TimeoutError, httpx.TimeoutException):
        raise SourceError("The address took too long to answer.") from None
    except (httpx.HTTPError, httpx.InvalidURL, UnicodeError):  # the text of these can hold the full address
        raise SourceError("The address could not be reached. Check it, and any headers you added.") from None


def _same_host(old: httpx.URL, new: httpx.URL) -> bool:
    """Another port can be another program. Going up from http to https is still the same place."""
    return (old.host, old.port) == (new.host, new.port) and new.scheme in (old.scheme, "https")


def _check_status(status: int, url: httpx.URL) -> None:
    if status in (401, 403, 404, 410) and url.host == "docs.google.com":
        raise SourceError(f"Google did not give out this sheet (HTTP {status}). {_PUBLISH}")
    if status in (401, 403):
        raise SourceError(f"The address refused access (HTTP {status}). Check the token and the headers.")
    if status == 404:
        raise SourceError("There is nothing at that address (HTTP 404). Check the path.")
    if 300 <= status < 400:
        raise SourceError("That address forwards to another one. Use the address it ends at.")
    if status >= 400:
        raise SourceError(f"The address answered with HTTP {status}.")


async def _read(res: httpx.Response) -> bytes:
    """The body, given up on as soon as it passes the limit, also while it is being unpacked."""
    limit = settings.MAX_UPLOAD_MB * 1024 * 1024
    encoding = res.headers.get("content-encoding", "identity").strip().lower()
    if encoding not in ("gzip", "x-gzip", "identity", ""):
        raise SourceError(f"The address answered in a compressed form that cannot be read here ({encoding[:20]}).")
    unpack = zlib.decompressobj(zlib.MAX_WBITS | 16) if "gzip" in encoding else None
    body = bytearray()
    async for chunk in res.aiter_raw():
        try:
            body += unpack.decompress(chunk, limit + 1 - len(body)) if unpack else chunk
        except zlib.error:
            raise SourceError("The answer was damaged on the way. Try again.") from None
        if len(body) > limit:
            raise file_limits.TooLarge(
                f"The answer is larger than {settings.MAX_UPLOAD_MB} MB, which is the limit. "
                "Ask the address for the last two years, or for fewer fields."
            )
    return bytes(body)


# ── Reading ───────────────────────────────────────────────────────────


def _read_answer(body: bytes, content_type: str, records_path: str | None) -> pl.DataFrame:
    """The first bytes decide, and the content type where they leave a doubt. Many servers send the wrong one."""
    kind = content_type.split(";")[0].strip().lower()
    start = body[:4096].removeprefix(codecs.BOM_UTF8).lstrip().lower()
    if not start:
        raise SourceError("The answer is empty.")
    if start.startswith((b"<!doctype html", b"<html")) or start.startswith(b"<") and "html" in kind:
        raise SourceError(f"This address gives a web page and not data. {_PUBLISH}")
    if kind not in _CSV_TYPES:
        if start.startswith((b"{", b"[")) or "json" in kind:
            return _to_frame(body, records_path)
        # Not said to be CSV, so it has to look like it.
        if start.startswith(b"<") or not re.search(rb"[,;\t|]", start.split(b"\n", 1)[0]):
            raise SourceError(_NEITHER)
    if etl_service.refusal(body, ".csv"):
        raise SourceError(_NEITHER)
    frame = etl_service.read_csv(body)
    if frame.is_empty():
        raise SourceError("The answer has no rows.")
    return frame


def _to_frame(body: bytes, records_path: str | None) -> pl.DataFrame:
    if body.count(b"{") + body.count(b"[") > _MOST_OBJECTS:
        raise file_limits.TooLarge(
            f"The answer holds more than {_MOST_OBJECTS:,} records or lists, which is the limit. "
            "Ask the address for the last two years."
        )
    try:
        payload = json.loads(body)
    except (ValueError, RecursionError):
        raise SourceError("The answer is not complete JSON. Check that the address works, then try again.") from None
    rows = [r for r in _coerce_to_records(payload, records_path) if isinstance(r, dict)]
    if not rows:
        raise SourceError("The answer has no list of records. Check the path to the records.")
    names: dict[str, None] = {}
    for row in rows:
        names.update(dict.fromkeys(row))
        # Records that share no fields would make a table as wide as it is long.
        file_limits.check_cells(0, len(names))
    file_limits.check_cells(len(rows), len(names))
    return file_limits.check_frame(pl.DataFrame([to_column(n, [r.get(n) for r in rows]) for n in names]))


def _coerce_to_records(payload: Any, records_path: str | None) -> list[Any]:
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
