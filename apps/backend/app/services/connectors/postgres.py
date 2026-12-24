"""PostgreSQL connector — loads a table into a Polars DataFrame."""
from __future__ import annotations

import contextlib
import logging
from collections.abc import Iterator
from typing import Any

import polars as pl
import psycopg
from psycopg import errors as pg
from psycopg import sql

from app.services import file_limits
from app.services.connectors import errors, guard
from app.services.connectors.errors import SAFE_TO_SHOW, SourceError
from app.services.connectors.frames import fetch
from app.services.connectors.newest import newest_column
from app.utils.net import public_addresses

logger = logging.getLogger(__name__)

STATEMENT_SECONDS = 60
_MOST_AT_ONCE = 32_000_000  # the driver takes in a whole batch before it hands over the first row


@contextlib.contextmanager
def _connect(
    cfg: dict[str, Any], addresses: list[str], seconds: float = guard.LOAD_SECONDS
) -> Iterator[psycopg.Connection]:
    """A read-only connection, closed afterwards. Values are passed separately, never as one string.

    `hostaddr` is where to connect, `host` the name the server's certificate is checked against.
    """
    with (
        guard.line_to(cfg, addresses, 5432, seconds, _MOST_AT_ONCE) as line,
        psycopg.connect(
            host=cfg["host"], hostaddr="127.0.0.1", port=line.port, dbname=cfg["database"],
            user=cfg["username"], password=cfg["password"], connect_timeout=10,
        ) as conn,
    ):
        conn.read_only = True
        yield conn


def _explain(exc: psycopg.Error, table: str = "") -> SourceError:
    # The driver's own text can hold the user name and the server's address. It is not logged either.
    logger.info("Postgres source failed: %s %s", type(exc).__name__, exc.sqlstate or "")
    text = str(exc).lower()
    if isinstance(exc, (pg.InvalidPassword, pg.InvalidAuthorizationSpecification)) or "authentication failed" in text:
        return SourceError(errors.REFUSED)
    if "role" in text and "does not exist" in text:
        return SourceError(errors.REFUSED)
    if isinstance(exc, pg.InvalidCatalogName) or ("database" in text and "does not exist" in text):
        return SourceError(errors.NO_DATABASE)
    if isinstance(exc, pg.UndefinedTable):
        return SourceError(errors.no_table(table))
    if isinstance(exc, pg.InsufficientPrivilege):
        return SourceError(errors.NOT_ALLOWED)
    if isinstance(exc, pg.QueryCanceled):
        return SourceError(errors.TOO_SLOW)
    if isinstance(exc, psycopg.OperationalError) and not exc.sqlstate:
        return SourceError(errors.UNREACHABLE)
    return SourceError(errors.other(exc.sqlstate))


async def _addresses(cfg: dict[str, Any]) -> list[str]:
    return await public_addresses(cfg["host"], cfg.get("port") or 5432)


async def test_connection(cfg: dict[str, Any]) -> tuple[bool, str]:
    """Returns (ok, message). Does not raise."""
    def _test() -> None:
        try:
            with _connect(cfg, addresses, guard.TEST_SECONDS) as conn:
                conn.execute("SELECT 1")
        except psycopg.Error as exc:
            raise _explain(exc) from None

    try:
        addresses = await _addresses(cfg)
        await guard.in_test_thread(_test)
    except SAFE_TO_SHOW as exc:
        return False, str(exc)
    return True, "Connection OK"


async def list_tables(cfg: dict[str, Any], schema: str = "public") -> list[str]:
    """Tables and views. A view is how someone loads part of a table that is too large."""
    addresses = await _addresses(cfg)

    def _list() -> list[str]:
        try:
            with _connect(cfg, addresses, guard.TEST_SECONDS) as conn:
                found = conn.execute(
                    "SELECT c.relname FROM pg_catalog.pg_class c "
                    "JOIN pg_catalog.pg_namespace n ON n.oid = c.relnamespace "
                    "WHERE n.nspname = %s AND c.relkind IN ('r', 'p', 'v', 'm', 'f') ORDER BY c.relname", (schema,),
                )
                return [r[0] for r in found]
        except psycopg.Error as exc:
            raise _explain(exc) from None
    return await guard.in_test_thread(_list)


async def load_table(
    cfg: dict[str, Any], table: str, limit: int = 100_000
) -> tuple[pl.DataFrame, str | None]:
    """Load up to `limit` rows, the newest first when the table has a date: returns (rows, ordered by)."""
    addresses = await _addresses(cfg)

    def _load() -> tuple[pl.DataFrame, str | None]:
        try:
            with _connect(cfg, addresses) as conn:
                return _newest_rows(conn, table, limit)
        except psycopg.Error as exc:
            raise _explain(exc, table) from None
    return await guard.in_load_thread(_load)


def _newest_rows(conn: psycopg.Connection, table: str, limit: int) -> tuple[pl.DataFrame, str | None]:
    columns = conn.execute(
        "SELECT column_name, data_type FROM information_schema.columns "
        "WHERE table_name = %s AND table_schema = ANY(current_schemas(false)) "
        "ORDER BY ordinal_position", (table,),
    ).fetchall()
    newest = newest_column([(r[0], r[1]) for r in columns])
    if newest:
        try:
            return _rows(conn, table, newest, limit), newest
        except pg.QueryCanceled:  # sorting a very large table without an index
            logger.info("Sorting by the newest date took too long; loading without an order")
            conn.rollback()
    return _rows(conn, table, None, limit), None


def _rows(conn: psycopg.Connection, table: str, newest: str | None, limit: int) -> pl.DataFrame:
    # LOCAL, because a pooler hands the same connection to someone else after this transaction.
    conn.execute(f"SET LOCAL statement_timeout = '{STATEMENT_SECONDS}s'")
    conn.execute("SET LOCAL TIME ZONE 'UTC'")
    query = sql.SQL("SELECT * FROM {}").format(sql.Identifier(table))
    if newest:
        query += sql.SQL(" ORDER BY {} DESC NULLS LAST").format(sql.Identifier(newest))
    # A named cursor stays on the server, so rows arrive a batch at a time.
    with conn.cursor(name="insightflow") as cur:
        cur.execute(query + sql.SQL(" LIMIT {}").format(sql.Literal(limit)))
        names = [d.name for d in cur.description or []]
        return fetch(cur, names, min(limit, file_limits.max_rows(len(names))))
