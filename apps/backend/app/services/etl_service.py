"""Read a dataset, from a file or a source, into rows that the rest of the app can use."""
from __future__ import annotations

import asyncio
import codecs
import contextlib
import os
import re
import tempfile
from collections.abc import Iterator
from typing import Any

import duckdb
import polars as pl

from app.services import file_limits, storage_service
from app.services.connectors.errors import SAFE_TO_SHOW, TooLarge, explained

__all__ = ["SAFE_TO_SHOW", "TooLarge"]  # used from here by everything that loads data

FILES = ("csv", "xlsx", "xls", "parquet")
DATABASE_ROW_LIMIT = 100_000
_COPY_ROWS = 50_000
_CHUNK = 1 << 20
_HEADER_BYTES = 64 * 1024  # room for a thousand long names

# ── What was uploaded ─────────────────────────────────────────────────

_OLD_OFFICE = b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"
_NOT_WHAT_IT_SAYS = {
    ".xlsx": file_limits.NOT_A_WORKBOOK,
    ".xls": "This file is named .xls but is not an Excel workbook. Open it in Excel, save it as .xlsx, and upload that.",
    ".parquet": "This file is named .parquet but is not a complete Parquet file. Write it again, or export it as CSV.",
    ".csv": "This file is named .csv but does not hold plain text. "
            "Save it as CSV in the program it came from, and upload that.",
}


def refusal(body: bytes, suffix: str) -> str | None:
    """Why this cannot be the kind of file its name says, in words for people. None when it can.

    A quick look, so that the person hears it at once. The file is measured when it is read.
    """
    if not body:
        return "This file is empty. Save it again where it came from, then upload it."
    if suffix[1:] not in FILES:
        return "This kind of file cannot be read here. Save it as CSV, Excel (.xlsx or .xls) or Parquet, then upload it."
    old_office = body.startswith(_OLD_OFFICE)
    if old_office and "EncryptedPackage".encode("utf-16-le") in body:
        return file_limits.PROTECTED
    fits = {
        ".xlsx": body.startswith(b"PK\x03\x04") and re.search(rb"xl/workbook\.xml", body, re.IGNORECASE),
        ".xls": old_office,
        ".parquet": body.startswith(b"PAR1") and body.endswith(b"PAR1") and len(body) > 8,
        ".csv": body.startswith((codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE)) or b"\0" not in body[:4096],
    }
    return None if fits[suffix] else _NOT_WHAT_IT_SAYS[suffix]


@contextlib.contextmanager
def _temporary_file(suffix: str) -> Iterator[str]:
    fd, path = tempfile.mkstemp(suffix=suffix)
    os.close(fd)
    try:
        yield path
    finally:
        with contextlib.suppress(OSError):
            os.unlink(path)


# ── CSV ───────────────────────────────────────────────────────────────


def _as_windows_1252(error: UnicodeError) -> tuple[str, int]:
    assert isinstance(error, UnicodeDecodeError)
    return error.object[error.start:error.end].decode("cp1252", "replace"), error.end


codecs.register_error("windows-1252", _as_windows_1252)


def _encoding(path: str) -> tuple[str, str] | None:
    """How to decode a CSV that is not UTF-8, or None. Excel saves the two other kinds.

    Only the bytes that are no UTF-8 are taken for Windows-1252, so one bad byte in a good file
    does not spoil every accent in it.
    """
    with open(path, "rb") as f:
        if f.read(2) in (codecs.BOM_UTF16_LE, codecs.BOM_UTF16_BE):
            return "utf-16", "replace"
        f.seek(0)
        decoder = codecs.getincrementaldecoder("utf-8")()
        try:
            while piece := f.read(_CHUNK):
                decoder.decode(piece)
            decoder.decode(b"", True)
        except UnicodeDecodeError:
            return "utf-8", "windows-1252"
    return None


def _load_csv(path: str) -> pl.DataFrame:
    found = _encoding(path)
    if not found:
        return _read_csv(path)
    with _temporary_file(".csv") as copy:
        with (
            open(path, encoding=found[0], errors=found[1], newline="") as old,
            open(copy, "w", encoding="utf-8", newline="") as new,
        ):
            while text := old.read(_CHUNK):
                new.write(text)
        return _read_csv(copy)


def read_csv(body: bytes) -> pl.DataFrame:
    """CSV that did not come as a file, such as the answer of a web address: the same reader and the same limits."""
    with _temporary_file(".csv") as path:
        with open(path, "wb") as f:
            f.write(body)
        return _load_polars(path, ".csv")


def _read_csv(path: str) -> pl.DataFrame:
    with open(path, "rb") as f:
        start = f.read(2 * _HEADER_BYTES)
    options: dict[str, Any] = {
        "separator": _separator(start),
        "eol_char": "\n" if b"\n" in start or b"\r" not in start else "\r",
        # Read everything as text. Letting the reader guess types turns "02139"
        # into 2139 and silently blanks values that break its guess; the cleaning
        # service infers types from the whole column and reports what it changed.
        "infer_schema": False,
        "truncate_ragged_lines": True,
        "encoding": "utf8-lossy",
    }

    def names(piece: bytes) -> list[str]:
        return pl.read_csv(piece, n_rows=0, **options).columns

    try:
        # Polars says how many columns there are, because it does not end the first line where Python does.
        # It gets a piece of the file, so a million names cost nothing. If a longer piece says something
        # else, the first line goes on after the first one.
        columns = names(start[:_HEADER_BYTES])
        if len(columns) > file_limits.MAX_COLUMNS:
            raise TooLarge(
                f"This file has more than {file_limits.MAX_COLUMNS:,} columns, which is the limit. {file_limits.EXPORT_LESS}"
            )
        if columns != names(start):
            raise TooLarge(
                f"The first line of this file is longer than {_HEADER_BYTES // 1024} kB. It should hold the column names only."
            )
        return pl.read_csv(path, n_rows=file_limits.max_rows(len(columns)) + 1, **options)
    except pl.exceptions.NoDataError:
        return pl.DataFrame()


def _separator(start: bytes) -> str:
    """The one that appears most in the first line with anything in it, outside quotes."""
    line = re.sub(rb'"[^"]*"', b"", start).removeprefix(codecs.BOM_UTF8).lstrip(b"\r\n").split(b"\n", 1)[0]
    counts = {sep: line.count(sep.encode()) for sep in (",", ";", "\t", "|")}
    best = max(counts, key=lambda k: counts[k])
    return best if counts[best] else ","


def _load_polars(local_path: str, suffix: str) -> pl.DataFrame:
    """Read a file, or raise TooLarge before it takes more memory than the server has."""
    file_limits.check_file_size(os.path.getsize(local_path))
    if suffix == ".csv":
        df = _load_csv(local_path)
    elif suffix == ".xlsx":
        with _temporary_file(suffix) as copy:
            file_limits.copy_first_sheet(local_path, copy)
            df = _read_excel(copy)
    elif suffix == ".xls":
        file_limits.check_xls(local_path)
        df = _read_excel(local_path)
    elif suffix == ".parquet":
        file_limits.check_parquet(local_path)
        df = pl.read_parquet(local_path)
    else:
        raise ValueError(f"Unsupported suffix {suffix}")
    return file_limits.check_frame(df)


def _read_excel(path: str) -> pl.DataFrame:
    # Types come from every row. From the first hundred, later text in a number column is lost.
    return pl.read_excel(path, infer_schema_length=None, raise_if_empty=False)


async def load_dataset_dataframe(s3_key: str) -> pl.DataFrame:
    suffix = "." + s3_key.rsplit(".", 1)[-1].lower()
    with _temporary_file(suffix) as path:
        await storage_service.download_to(s3_key, path)
        return await asyncio.to_thread(explained, _load_polars, path, suffix, failed=(
            f"This file could not be read as {suffix[1:].upper()}. Open it, save it again and upload the new copy."
        ))


def register_in_duckdb(conn: duckdb.DuckDBPyConnection, df: pl.DataFrame, table: str = "data") -> None:
    """Copy a Polars frame into a real DuckDB table, keeping exact types and row order."""
    target = f'CREATE OR REPLACE TABLE "{table}" AS'
    try:
        # In parts, because Arrow keeps a second copy of whatever is handed over.
        for part in df.iter_slices(_COPY_ROWS) if len(df) else [df]:
            conn.register("_incoming", part.to_arrow())
            conn.execute(f"{target} SELECT * FROM _incoming")
            conn.unregister("_incoming")
            target = f'INSERT INTO "{table}"'
    except duckdb.Error as exc:
        if "could not allocate" not in str(exc):
            raise
        # DuckDB sets aside 256 kB or more for each column, so a wide table can pass DUCKDB_MEMORY_LIMIT
        # with far fewer cells than MAX_CELLS.
        raise TooLarge(
            f"This data is too wide to analyse here: {df.width:,} columns and {df.height:,} rows. "
            "Export fewer columns, or the last two years."
        ) from exc


def _json_safe(v: Any) -> Any:
    import datetime
    import decimal
    import math
    import uuid

    if isinstance(v, str):
        return v.replace("\0", "")  # Postgres refuses it, in text and in JSON
    if v is None or isinstance(v, (bool, int)):
        return v
    if isinstance(v, float):
        return v if math.isfinite(v) else None
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dict):
        return {_json_safe(str(k)): _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in v]
    if isinstance(v, (datetime.timedelta, uuid.UUID)):
        return str(v)
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return v


def infer_schema(df: pl.DataFrame) -> dict[str, Any]:
    columns = []
    for col, dtype in df.schema.items():
        kind = _polars_dtype_kind(dtype)
        columns.append({"name": _json_safe(col), "type": kind, "polars_type": str(dtype)})
    sample = [_json_safe(r) for r in df.head(5).to_dicts()]
    return {
        "columns": columns,
        "sample_rows": sample,
        "row_count": len(df),
        "col_count": len(df.columns),
    }


def _polars_dtype_kind(dtype: Any) -> str:
    s = str(dtype).lower()
    if "int" in s or "float" in s or "decimal" in s:
        return "numeric"
    if "date" in s or "time" in s:
        return "datetime"
    if "bool" in s:
        return "boolean"
    return "categorical"


Fetched = list[tuple[pl.DataFrame, str | None]]


async def fetch(dataset: Any) -> Fetched:
    """The rows of a connected source, for `load_clean`. Nothing for a file, which is read there.

    Call it before taking a turn at heavy work: someone else's server can take minutes.
    """
    return [] if dataset.source_type in FILES else [await load_universal(dataset)]


async def load_clean(dataset: Any, fetched: Fetched) -> tuple[pl.DataFrame, dict[str, Any]]:
    """The one way to get a dataset's rows: loaded, then cleaned. It empties `fetched`.

    Everything that reads data (profile, SQL, monitoring, reports) goes through
    here, so the columns the AI is told about are the columns SQL can query.
    """
    from app.services.cleaning_service import clean_columns

    raw, newest_by = fetched.pop() if fetched else await load_universal(dataset)
    most = min(DATABASE_ROW_LIMIT, file_limits.max_rows(raw.width))
    cut_off = dataset.source_type in ("postgres", "mysql") and len(raw) >= most
    columns = raw.get_columns()
    del raw  # now `columns` is the only hold on the raw text, and cleaning lets go of it bit by bit
    df, report = await asyncio.to_thread(explained, clean_columns, columns, failed="This data could not be cleaned.")
    if cut_off:
        which = f"the newest {most:,} rows by {newest_by}" if newest_by else f"{most:,} rows"
        report["warnings"].insert(0, f"Only {which} were loaded from this table. Totals cover those rows only.")
        report["row_limit"] = {"rows": most, "newest_first": bool(newest_by)}
    return df, report


async def load_universal(dataset: Any) -> tuple[pl.DataFrame, str | None]:
    """Universal loader — branches on dataset.source_type.

    Returns the rows, and the column a cut-off table was ordered by, newest first.

    For files (csv/excel/parquet): downloads from S3 via load_dataset_dataframe.
    For DBs (postgres/mysql): decrypts connection and queries the configured table.
    For a web address: fetches JSON or CSV.
    """
    from app.services.connectors import mysql as mysql_conn
    from app.services.connectors import postgres as pg_conn
    from app.services.connectors import rest_api as api_conn
    from app.utils.encryption import decrypt

    st = dataset.source_type
    if st in FILES:
        return await load_dataset_dataframe(dataset.file_path), None

    if not dataset.connection:
        raise ValueError(f"Dataset {dataset.id} has no connection config for source_type={st}")

    # Connection JSON has at minimum: {"_encrypted": "<fernet-string>"}
    # which decrypts to the full connection dict (so secrets never sit unencrypted)
    raw_enc = dataset.connection.get("_encrypted")
    if not raw_enc:
        raise ValueError("Connection config missing _encrypted field")
    cfg = _json_loads_safe(decrypt(raw_enc))

    if st == "postgres":
        return await pg_conn.load_table(cfg, cfg["table"], DATABASE_ROW_LIMIT)
    if st == "mysql":
        return await mysql_conn.load_table(cfg, cfg["table"], DATABASE_ROW_LIMIT)
    if st == "api":
        return await api_conn.load_payload(cfg), None
    raise ValueError(f"Unsupported source_type: {st}")


def _json_loads_safe(s: str) -> dict[str, Any]:
    import json
    return json.loads(s)
