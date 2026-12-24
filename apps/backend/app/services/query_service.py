"""Query execution on a sandboxed, in-memory DuckDB per dataset.

Each load of a dataset leaves its cleaned rows in storage as Parquet. Every answer comes
from that copy, opened in its own DuckDB database, so what a receipt says was loaded is
what was queried. The engine is then locked: no file system, no network, no configuration
changes. SQL text is still validated first, but the sandbox is what makes a bypass harmless.
"""
from __future__ import annotations

import asyncio
import contextlib
import logging
import os
import re
import tempfile
import threading
import time
from collections import OrderedDict
from collections.abc import Awaitable, Callable, Coroutine
from dataclasses import dataclass
from pathlib import Path
from typing import Any

import duckdb
import polars as pl
from botocore.exceptions import ClientError
from fastapi import HTTPException
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.orm.attributes import set_committed_value

from app.config import settings
from app.models.dataset import Dataset
from app.models.query import Query
from app.models.user import User
from app.schemas.query import SQLQueryResponse
from app.services import etl_service, storage_service
from app.services.ai.sql_safety import enforce_limit, validate_sql
from app.utils.heavy import heavy_work

logger = logging.getLogger(__name__)

MAX_ROWS = 1000
# Rows alone do not bound an answer: one value can hold any amount of text. Measured roughly as JSON.
MAX_ANSWER_BYTES = 3_000_000
MAX_STORED_BYTES = 1_000_000

# Least-recently-used first. Small on purpose: the free tier has 512 MB of RAM.
_CONNECTIONS: OrderedDict[str, tuple[str, duckdb.DuckDBPyConnection]] = OrderedDict()
# Loads under way, by dataset and version. Everyone who needs the same rows waits for the same one.
_LOADS: dict[tuple[str, str], asyncio.Task[Any]] = {}

# What a load works out. A caller whose copy of the row is older is given all of it.
_FROM_A_LOAD = (
    "clean_path", "last_refreshed", "schema_info", "sensitive_columns", "eda_report", "cleaning_report",
    "kpis", "pulse", "row_count", "col_count", "source_error",
)


class QueryError(Exception):
    """SQL was rejected, failed, or ran too long. The message is safe to show."""


class DataUnavailable(QueryError):
    """The rows could not be loaded, so no SQL would have worked. The message is safe to show."""


@dataclass
class QueryResult:
    columns: list[str]
    rows: list[list[Any]]
    elapsed_ms: int
    truncated: bool = False

    def records(self) -> list[dict[str, Any]]:
        return [dict(zip(self.columns, r, strict=True)) for r in self.rows]

    def to_store(self) -> dict[str, Any]:
        """What is kept of it in our own database, which is small. Of a large result, only the first rows."""
        room, kept = MAX_STORED_BYTES, 0
        for row in self.rows:
            room -= _size(row)
            if room < 0:
                break
            kept += 1
        return {"columns": self.columns, "rows": self.rows[:kept], "truncated": self.truncated or kept < len(self.rows)}


# ── Functions that build long values ──────────────────────────────────

# `repeat('x', 1000000)` turns a small number into a value of any size. DuckDB works out 2,048 rows at once and does
# not count that text towards its memory limit, so one such query could end the process. A macro of the same name is
# found first. The validator refuses `system.`, which is the only way to call the function behind it.
_LONGEST = 5000
_TOO_LONG = (
    f"A text or list in this query is too long. Keep each one under {_LONGEST:,} characters or items. "
    "A longer series works as a table: FROM generate_series(...)."
)


def _capped(name: str, *forms: tuple[str, str]) -> str:
    """`forms` are (arguments, when to refuse)."""
    return f"CREATE MACRO {name}" + ", ".join(
        f"({args}) AS CASE WHEN {refuse} THEN error('{_TOO_LONG}') ELSE system.main.{name}({args}) END"
        for args, refuse in forms
    )


_FAR = f"TRY(a + s * {_LONGEST})"  # the furthest a series may go, which can be past the last date there is
_SERIES = (
    ("b", f"b > {_LONGEST}"),
    ("a, b", f"b - a > {_LONGEST}"),
    ("a, b, s", f"CASE WHEN a + s > a THEN {_FAR} < b ELSE {_FAR} > b END"),
)
_ARGUMENTS = ["f", *(f"f, {', '.join(f'a{i}' for i in range(n))}" for n in range(1, 13))]
_CAPS = [
    _capped("repeat", ("s, n", f"len(s) * n > {_LONGEST}")),
    _capped("lpad", ("s, n, c", f"n > {_LONGEST}")),
    _capped("rpad", ("s, n, c", f"n > {_LONGEST}")),
    _capped("bitstring", ("s, n", f"n > {_LONGEST}")),
    _capped("range", *_SERIES),
    _capped("generate_series", *_SERIES),
    *(_capped(f, ("l, n", f"n > {_LONGEST}"), ("l, n, v", f"n > {_LONGEST}")) for f in ("list_resize", "array_resize")),
    # A width of five digits, or one that is itself an argument.
    _capped("format", *((a, r"regexp_matches(f, '\{[^{}]*(\d{5}|:[^{}]*\{)')") for a in _ARGUMENTS)),
    _capped("printf", *((a, r"regexp_matches(f, '%[^a-zA-Z%]*(\d{5}|\*)')") for a in _ARGUMENTS)),
    _capped("replace", ("s, a, b", f"strlen(b) > 20 AND strlen(s) * strlen(b) > {_LONGEST * 20}")),
]


def open_sandbox(df: pl.DataFrame) -> duckdb.DuckDBPyConnection:
    """Create a locked database holding one table called `data`."""
    conn = duckdb.connect(config={"threads": 1})
    conn.execute(f"SET memory_limit='{settings.DUCKDB_MEMORY_LIMIT}'")
    etl_service.register_in_duckdb(conn, df, "data")
    for macro in _CAPS:
        conn.execute(macro)
    conn.execute("SET python_enable_replacements=false")
    conn.execute("SET enable_external_access=false")
    conn.execute("SET lock_configuration=true")
    return conn


# ── The saved copy ────────────────────────────────────────────────────


@contextlib.contextmanager
def _temporary_file():
    fd, path = tempfile.mkstemp(suffix=".parquet")
    os.close(fd)
    try:
        yield path
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)


async def save_copy(dataset: Dataset, df: pl.DataFrame) -> str:
    """Store the cleaned rows and return their storage key."""
    def pack() -> bytes:
        with _temporary_file() as path:
            df.write_parquet(path)
            return Path(path).read_bytes()

    body = await asyncio.to_thread(pack)
    return await storage_service.upload_bytes(body, "clean.parquet", dataset.workspace_id, prefix="clean")


async def discard(*keys: str | None) -> None:
    """Delete stored files that nothing points to any more. A failure only leaves a stray file."""
    for key in filter(None, keys):
        try:
            await storage_service.delete_object(key)
        except Exception as exc:
            logger.warning("Orphaned storage object: key=%s err=%s", key, exc)


def _is_missing(exc: Exception) -> bool:
    if isinstance(exc, ClientError):
        return exc.response.get("Error", {}).get("Code") in ("NoSuchKey", "404")
    return isinstance(exc, FileNotFoundError)


async def _open_copy(key: str, version: str, path: str) -> duckdb.DuckDBPyConnection | None:
    """None when that copy is gone, because a newer load took its place."""
    with _temporary_file() as local:
        try:
            await storage_service.download_to(path, local)
            async with heavy_work():
                evict_dataset(key)
                _make_room()
                df = await asyncio.to_thread(pl.read_parquet, local, memory_map=False)
                return await _install(key, version, df)
        except Exception as exc:
            if _is_missing(exc):
                return None
            logger.exception("Could not open the saved copy of %s", key)
            raise DataUnavailable("The rows of this dataset could not be loaded. Try again in a minute.") from exc


async def _load(dataset: Dataset) -> tuple[duckdb.DuckDBPyConnection, Dataset | None]:
    """Open the saved copy. Also returns the row as it is now, when the caller's was out of date."""
    from app.database.session import AsyncSessionLocal

    dataset_id, path = dataset.id, getattr(dataset, "clean_path", None)
    if path:
        conn = await _open_copy(str(dataset_id), _version(dataset), path)
        if conn:
            return conn, None

    async with AsyncSessionLocal() as db:
        row = await db.get(Dataset, dataset_id)
        if row is None:
            raise DataUnavailable("This dataset has been deleted.")
        if not row.clean_path or row.clean_path == path:
            if row.eda_status in ("pending", "running"):
                raise DataUnavailable("This dataset is still being analysed. Try again in a minute.")
            row = await _load_in_full(db, row)
    key, version = str(dataset_id), _version(row)
    conn = _cached(key, version) or await _open_copy(key, version, row.clean_path or "")
    if not conn:
        raise DataUnavailable("This dataset was loaded again just now. Try once more.")
    return conn, row


async def _load_in_full(db: AsyncSession, row: Dataset) -> Dataset:
    """For a dataset from before copies were kept, or one whose copy is gone. Once, so that figures and rows agree."""
    from app.services import pipeline  # imports this module

    dataset_id, path = row.id, row.clean_path
    try:
        await pipeline.refresh_dataset(db, row, introduce=False)
        return row
    except DataUnavailable:
        raise
    except pipeline.Superseded as exc:
        await db.rollback()
        newer = await db.get(Dataset, dataset_id, populate_existing=True)
        if newer is None or not newer.clean_path or newer.clean_path == path:
            raise DataUnavailable("This dataset is being loaded again. Try again in a minute.") from exc
        return newer
    except Exception as exc:
        logger.exception("Could not load %s in full", dataset_id)
        raise DataUnavailable("The rows of this dataset could not be loaded. Try again in a minute.") from exc


# ── The cache ─────────────────────────────────────────────────────────


def _cached(key: str, version: str) -> duckdb.DuckDBPyConnection | None:
    found = _CONNECTIONS.get(key)
    if found is None or found[0] != version:
        return None
    _CONNECTIONS.move_to_end(key)
    return found[1]


async def _once(key: str, version: str, build: Callable[[], Coroutine[Any, Any, Any]]) -> Any:
    """Everyone who needs the same database waits for one build of it, which goes on when a caller gives up."""
    task = _LOADS.get((key, version))
    if task is None:
        task = _LOADS[key, version] = asyncio.create_task(build())

        def finished(done: asyncio.Task[Any]) -> None:
            _LOADS.pop((key, version), None)
            if not done.cancelled() and done.exception():
                logger.info("Loading %s failed: %s", key, type(done.exception()).__name__)

        task.add_done_callback(finished)
    return await asyncio.shield(task)


async def get_or_load_duckdb(dataset: Dataset) -> duckdb.DuckDBPyConnection:
    key, version = str(dataset.id), _version(dataset)
    conn = _cached(key, version)
    if conn:
        return conn
    conn, row = await _once(key, version, lambda: _load(dataset))
    if row is not None:
        for name in _FROM_A_LOAD:
            set_committed_value(dataset, name, getattr(row, name))
    return conn


async def companion(
    dataset: Dataset, name: str, build: Callable[[], Awaitable[duckdb.DuckDBPyConnection]]
) -> duckdb.DuckDBPyConnection:
    """A second database made from the same rows, such as one with private values replaced.

    It takes a place in the cache like any other, and goes when the dataset is loaded again.
    Put anything else it depends on in `name`. `build` runs as heavy work, so it must not load the dataset itself.
    """
    key, version = f"{dataset.id}:{name}", _version(dataset)

    async def made() -> duckdb.DuckDBPyConnection:
        async with heavy_work():
            _make_room()
            conn = await build()
        _keep(key, version, conn)
        return conn

    return _cached(key, version) or await _once(key, version, made)


def _version(dataset: Dataset) -> str:
    """When the data was loaded. Another process may have refreshed it since we cached it."""
    loaded = getattr(dataset, "last_refreshed", None)
    return loaded.replace(tzinfo=None).isoformat() if loaded else ""


def _make_room() -> None:
    """For one more database. Before it is built, or the server holds one more than it has memory for."""
    while len(_CONNECTIONS) >= settings.DUCKDB_CACHE_SIZE:
        # Do not close it: a running query may hold a cursor. Dropping the
        # reference frees the memory as soon as that cursor finishes.
        _CONNECTIONS.popitem(last=False)


def _keep(key: str, version: str, conn: duckdb.DuckDBPyConnection) -> None:
    _CONNECTIONS.pop(key, None)
    _make_room()
    _CONNECTIONS[key] = (version, conn)


async def _install(key: str, version: str, df: pl.DataFrame) -> duckdb.DuckDBPyConnection:
    evict_dataset(key)  # first, so the old rows and the new are not held together
    _make_room()
    conn = await asyncio.to_thread(open_sandbox, df)
    _keep(key, version, conn)
    return conn


async def prime(dataset: Dataset, df: pl.DataFrame) -> None:
    """Load an already-cleaned frame, replacing whatever was cached."""
    await _install(str(dataset.id), _version(dataset), df)


def evict_dataset(dataset_id: str) -> None:
    for key in [k for k in _CONNECTIONS if k.split(":")[0] == str(dataset_id)]:
        del _CONNECTIONS[key]


# ── Running SQL ───────────────────────────────────────────────────────


# Types whose values have no fixed size.
_OPEN_ENDED = re.compile(r"CHAR|BLOB|BIT|JSON|STRUCT|MAP|UNION|VARIANT|BIGNUM|\[")
# What can make one value much longer than those in the table.
_COLLECTS = re.compile(
    r"\|\||[\[{]|\b(string_agg|group_concat|listagg|list\w*|array_\w+|map\w*|histogram|json_\w+|to_json|concat\w*|recursive)\b",
    re.IGNORECASE,
)
_WRAPPED = "FROM ("


def _too_large() -> str:
    return (
        f"The answer is larger than {MAX_ANSWER_BYTES / 1e6:g} MB. Choose fewer columns or rows, "
        "or shorten long text with left(column, 100)."
    )


def _size(value: Any) -> int:
    if isinstance(value, str):
        return len(value) if value.isascii() else 3 * len(value)
    if isinstance(value, (bytes, bytearray)):
        return 2 * len(value)
    if isinstance(value, dict):
        return sum(map(_size, value)) + sum(map(_size, value.values()))
    if isinstance(value, (list, tuple)):
        return sum(map(_size, value))
    return 4


def _measured(cursor: duckdb.DuckDBPyConnection, sql: str) -> tuple[str, list[str] | None]:
    """The same query, stopped inside DuckDB when one value is too large, because handing it over copies it.

    Also returns the names of the columns, which the query around it does not keep.
    """
    if not _COLLECTS.search(sql):
        return sql, None
    try:
        columns = [(name, kind) for name, kind, *_ in cursor.execute(f"DESCRIBE {sql}").fetchall()]
    except duckdb.Error:
        return sql, None  # running it gives the same error with the right place
    if not any(_OPEN_ENDED.search(kind) for _, kind in columns):
        return sql, None

    def picked(i: int, kind: str) -> str:
        if not _OPEN_ENDED.search(kind):
            return f"c{i}"
        size = f"octet_length(c{i})" if kind in ("BLOB", "BIT") else f"strlen(c{i}::VARCHAR)"
        return f"CASE WHEN {size} > {MAX_ANSWER_BYTES} THEN error('{_too_large()}') ELSE c{i} END"

    names = ", ".join(f"c{i}" for i in range(len(columns)))
    values = ", ".join(picked(i, kind) for i, (_, kind) in enumerate(columns))
    return f"{_WRAPPED}{sql}\n) AS answer({names}) SELECT {values}", [name for name, _ in columns]


def _run(cursor: duckdb.DuckDBPyConnection, sql: str, params: list[Any] | None, max_rows: int):
    sql, columns = (sql, None) if params else _measured(cursor, sql)
    # Everyone asking about this dataset shares the table, so no statement may change it.
    cursor.execute("BEGIN TRANSACTION READ ONLY")
    try:
        res = cursor.execute(sql, params) if params else cursor.execute(sql)
        shape = res.description or []
        weighed = [i for i, d in enumerate(shape) if _OPEN_ENDED.search(str(d[1]))]
        room = MAX_ANSWER_BYTES
        rows: list[tuple[Any, ...]] = []
        while len(rows) <= max_rows and (row := res.fetchone()) is not None:
            room -= 4 * len(row)
            for i in weighed:
                room -= len(v) if type(v := row[i]) is str and v.isascii() else _size(v)
            if room < 0:
                raise QueryError(_too_large())
            rows.append(row)
        return columns or [d[0] for d in shape], rows
    finally:
        with contextlib.suppress(duckdb.Error):
            cursor.execute("ROLLBACK")


def _in_place(message: str) -> str:
    """DuckDB's message, with the place of the error as in the query before `_measured` put another around it."""
    head, line, place = message.partition(f"\nLINE 1: {_WRAPPED}")
    if not line:
        return message
    text, _, caret = place.partition("\n")
    return f"{head}\nLINE 1: {text}\n{caret[len(_WRAPPED):]}"


_stopping: set[asyncio.Task[None]] = set()  # a task that nothing refers to can disappear before it is done


async def _stop(cursor: duckdb.DuckDBPyConnection, query: asyncio.Task[Any]) -> None:
    """End a query nobody waits for. An interrupt that comes before it has started is lost, so keep asking."""
    while not query.done():
        cursor.interrupt()
        await asyncio.wait({query}, timeout=0.05)
    query.exception()
    cursor.close()


async def run_sql(
    dataset: Dataset,
    sql: str,
    *,
    params: list[Any] | None = None,
    max_rows: int = MAX_ROWS,
    conn: duckdb.DuckDBPyConnection | None = None,
) -> QueryResult:
    """Execute SQL we already trust to be a single SELECT. Raises QueryError, which quotes no private value.

    `conn` runs it on another database than the dataset's own, see `companion`.
    """
    from app.services import privacy  # imports this module

    own = conn is None
    conn = conn or await get_or_load_duckdb(dataset)
    cursor = conn.cursor()
    start = time.perf_counter()
    given_up = threading.Event()

    def work() -> tuple[list[str], list[tuple[Any, ...]]]:
        if given_up.is_set():
            raise QueryError("This query was stopped before it started.")
        return _run(cursor, sql, params, max_rows)

    task = asyncio.create_task(asyncio.to_thread(work))
    try:
        columns, rows = await asyncio.wait_for(asyncio.shield(task), timeout=settings.SQL_TIMEOUT_SECONDS)
    except (TimeoutError, asyncio.CancelledError) as exc:
        given_up.set()
        stopping = asyncio.create_task(_stop(cursor, task))
        _stopping.add(stopping)
        stopping.add_done_callback(_stopping.discard)
        if isinstance(exc, asyncio.CancelledError):
            raise
        await asyncio.wait({stopping}, timeout=2)
        raise QueryError(
            f"The query took longer than {settings.SQL_TIMEOUT_SECONDS} seconds and was stopped."
        ) from exc
    except duckdb.OutOfMemoryException as exc:
        raise QueryError(
            "This query needs more memory than the server has. Add a filter, or group into fewer rows."
        ) from exc
    except duckdb.Error as exc:
        message = str(exc)
        for limit in (_too_large(), _TOO_LONG):
            if limit in message:
                raise QueryError(limit) from None
        message = _in_place(message)
        # Without the cause, which would put the first message in the log.
        raise QueryError(privacy.safe_error(dataset, message, sql) if own else message) from None
    except (OverflowError, ValueError) as exc:  # an interval of millions of years, for one
        raise QueryError("A value in the answer cannot be shown. Turn it into text: CAST(column AS VARCHAR).") from exc
    finally:
        if not given_up.is_set():  # otherwise `_stop` closes it, once nothing uses it
            cursor.close()
    truncated = len(rows) > max_rows
    out = [[etl_service._json_safe(v) for v in row] for row in rows[:max_rows]]
    return QueryResult(columns, out, int((time.perf_counter() - start) * 1000), truncated)


async def run_untrusted_sql(dataset: Dataset, sql: str, *, max_rows: int = MAX_ROWS) -> QueryResult:
    """Validate then execute SQL written by a person or a model."""
    ok, reason = validate_sql(sql)
    if not ok:
        raise QueryError(f"SQL rejected: {reason}")
    return await run_sql(dataset, enforce_limit(sql, max_rows + 1), max_rows=max_rows)


async def preview(dataset: Dataset, limit: int) -> list[dict[str, Any]]:
    res = await run_sql(dataset, f"SELECT * FROM data LIMIT {int(limit)}", max_rows=limit)
    return res.records()


async def run_user_sql(
    *,
    db: AsyncSession,
    user: User,
    dataset: Dataset,
    sql: str,
) -> SQLQueryResponse:
    try:
        res = await run_untrusted_sql(dataset, sql)
    except DataUnavailable as exc:
        raise HTTPException(503, str(exc)) from exc
    except QueryError as exc:
        raise HTTPException(400, str(exc)) from exc
    query = Query(
        dataset_id=dataset.id,
        user_id=user.id,
        type="sql",
        provider=None,
        input_text=sql,
        generated_sql=sql,
        result_data=res.to_store(),
        execution_ms=res.elapsed_ms,
    )
    db.add(query)
    await db.commit()
    await db.refresh(query)
    return SQLQueryResponse(
        query_id=query.id,
        result_data={"columns": res.columns, "rows": res.rows, "truncated": res.truncated},
        execution_ms=res.elapsed_ms,
    )
