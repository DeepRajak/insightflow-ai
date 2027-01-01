"""MySQL connector: loads a table into a Polars DataFrame.

The driver is imported on first use, so a server without it still starts.
"""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from typing import Any

import polars as pl

from app.services import file_limits
from app.services.connectors import errors, guard
from app.services.connectors.errors import SAFE_TO_SHOW, SourceError
from app.services.connectors.frames import fetch
from app.services.connectors.newest import newest_column
from app.utils.net import public_addresses

logger = logging.getLogger(__name__)

_MOST_AT_ONCE = 32_000_000  # one row can hold a gigabyte, and the driver takes in all of it
_MOST_TABLES = 5_000  # a server decides how many it sends
_TIMED_OUT = (3024, 1969)  # MySQL, MariaDB
_REASONS = {
    1045: errors.REFUSED, 1698: errors.REFUSED, 1044: errors.NOT_ALLOWED, 1142: errors.NOT_ALLOWED,
    1049: errors.NO_DATABASE, 2002: errors.UNREACHABLE, 2003: errors.UNREACHABLE, 2005: errors.UNREACHABLE,
    2006: errors.UNREACHABLE, 2013: errors.UNREACHABLE, 2055: errors.UNREACHABLE,
    **dict.fromkeys(_TIMED_OUT, errors.TOO_SLOW),
}


def _driver() -> Any:
    try:
        import mysql.connector
    except ImportError as exc:
        raise SourceError("MySQL sources are not available on this server.") from exc
    return mysql.connector


class _Cursor:
    """The driver's own, which also tells the line when rows were handed over.

    A whole table is one answer here, so without that the line would count all of it as held in memory.
    """

    def __init__(self, cursor: Any, line: guard.Line) -> None:
        self._cursor, self._line = cursor, line

    def fetchmany(self, size: int) -> Any:
        rows = self._cursor.fetchmany(size)
        self._line.rows_taken()
        return rows

    def __getattr__(self, name: str) -> Any:
        return getattr(self._cursor, name)


@contextlib.contextmanager
def _cursor(
    cfg: dict[str, Any], addresses: list[str], table: str = "", seconds: float = guard.LOAD_SECONDS
) -> Iterator[Any]:
    """A cursor on a connection that is closed afterwards. Errors become sentences.

    No name is lost by connecting over a line: this driver is not told to check certificates,
    and neither sends nor needs the name of the server.
    """
    driver = _driver()
    with guard.line_to(cfg, addresses, 3306, seconds, _MOST_AT_ONCE) as line:
        conn = None
        try:
            conn = driver.connect(
                host="127.0.0.1", port=line.port, database=cfg["database"],
                user=cfg["username"], password=cfg["password"], connection_timeout=10,
                allow_local_infile=False,  # or the server could ask for files from this machine
            )
            yield _Cursor(conn.cursor(), line)
        except BaseException as exc:
            line.cut()  # or closing the connection would read every row still on its way
            if not isinstance(exc, driver.Error):
                raise
            # The driver's own text can hold the user name and the server's address. It is not logged either.
            logger.info("MySQL source failed: %s %s", type(exc).__name__, exc.errno)
            reason = errors.no_table(table) if exc.errno == 1146 else _REASONS.get(exc.errno, errors.other(exc.errno))
            raise SourceError(reason) from None
        finally:
            if conn is not None:
                with contextlib.suppress(Exception):  # rows that were not read are no reason to fail
                    conn.close()


def _text(value: Any) -> str:
    return value.decode() if isinstance(value, (bytes, bytearray)) else str(value)


def _name(name: str) -> str:
    return "`" + name.replace("`", "``") + "`"


async def _addresses(cfg: dict[str, Any]) -> list[str]:
    return await public_addresses(cfg["host"], int(cfg.get("port") or 3306))


async def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Returns (ok, message). Does not raise."""
    def _test() -> None:
        with _cursor(cfg, addresses, seconds=guard.TEST_SECONDS) as cur:
            cur.execute("SELECT 1")
            cur.fetchone()

    try:
        addresses = await _addresses(cfg)
        await guard.in_test_thread(_test)
    except SAFE_TO_SHOW as exc:
        return False, str(exc)
    return True, "Connection OK"


async def list_tables(cfg: dict[str, Any]) -> list[str]:
    addresses = await _addresses(cfg)

    def _list() -> list[str]:
        with _cursor(cfg, addresses, seconds=guard.TEST_SECONDS) as cur:
            cur.execute("SHOW TABLES")
            return [_text(r[0]) for r in cur.fetchmany(_MOST_TABLES)]
    return await guard.in_test_thread(_list)


async def load_table(
    cfg: dict[str, Any], table: str, limit: int = 100_000
) -> tuple[pl.DataFrame, str | None]:
    """Load up to `limit` rows, the newest first when the table has a date: returns (rows, ordered by)."""
    addresses = await _addresses(cfg)

    def _load() -> tuple[pl.DataFrame, str | None]:
        with _cursor(cfg, addresses, table) as cur:
            return _newest_rows(cur, table, limit)
    return await guard.in_load_thread(_load)


def _newest_rows(cur: Any, table: str, limit: int) -> tuple[pl.DataFrame, str | None]:
    cur.execute("SET time_zone = '+00:00'")
    for timeout in (f"max_execution_time = {guard.STATEMENT_SECONDS * 1000}", f"max_statement_time = {guard.STATEMENT_SECONDS}"):
        try:
            cur.execute(f"SET SESSION {timeout}")
            break
        except _driver().Error:  # the second spelling is MariaDB's
            continue
    cur.execute(f"SHOW COLUMNS FROM {_name(table)}")
    columns = [(_text(r[0]), _text(r[1])) for r in cur.fetchmany(file_limits.MAX_COLUMNS + 1)]
    limit = min(limit, file_limits.max_rows(len(columns)))
    query = f"SELECT * FROM {_name(table)}"
    newest = newest_column(columns)
    if newest:
        try:
            cur.execute(f"{query} ORDER BY {_name(newest)} DESC LIMIT {limit}")
            return fetch(cur, [d[0] for d in cur.description], limit), newest
        except _driver().Error as exc:
            if exc.errno not in _TIMED_OUT:
                raise
            logger.info("Sorting by the newest date took too long; loading without an order")
    cur.execute(f"{query} LIMIT {limit}")
    return fetch(cur, [d[0] for d in cur.description], limit), None
