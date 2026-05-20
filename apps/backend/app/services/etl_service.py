"""File ingestion — load from S3 into DuckDB, return schema + preview rows.

Magic-byte validation lives here so the upload endpoint can reject early.
"""
from __future__ import annotations

import logging
import os
import tempfile
from typing import Any

import duckdb
import polars as pl

from app.services import storage_service

logger = logging.getLogger(__name__)

# Magic byte signatures (no python-magic dependency — keeps Windows native dev simpler).
MAGIC_BYTES = {
    ".xlsx": [b"PK\x03\x04"],            # zip-based
    ".xls": [b"\xd0\xcf\x11\xe0\xa1\xb1\x1a\xe1"],  # OLE compound document
    ".parquet": [b"PAR1"],
    ".csv": None,                         # CSV has no reliable magic — accept anything text-like
}


def validate_magic_bytes(body: bytes, suffix: str) -> bool:
    sigs = MAGIC_BYTES.get(suffix)
    if sigs is None:
        # CSV — sanity-check it's text
        try:
            body[:4096].decode("utf-8")
            return True
        except UnicodeDecodeError:
            try:
                body[:4096].decode("latin-1")
                return True
            except UnicodeDecodeError:
                return False
    return any(body.startswith(sig) for sig in sigs)


def _load_polars(local_path: str, suffix: str) -> pl.DataFrame:
    if suffix == ".csv":
        # try_parse_dates=False — cleaning_service does permissive date inference.
        # Polars' strict parser otherwise errors on mixed date formats.
        return pl.read_csv(
            local_path,
            try_parse_dates=False,
            infer_schema_length=1000,
            ignore_errors=True,
            null_values=["", "NA", "N/A", "null", "NULL"],
        )
    if suffix in (".xlsx", ".xls"):
        return pl.read_excel(local_path)
    if suffix == ".parquet":
        return pl.read_parquet(local_path)
    raise ValueError(f"Unsupported suffix {suffix}")


async def load_dataset_dataframe(s3_key: str) -> pl.DataFrame:
    body = await storage_service.download_bytes(s3_key)
    suffix = "." + s3_key.rsplit(".", 1)[-1].lower()
    fd, path = tempfile.mkstemp(suffix=suffix)
    try:
        with os.fdopen(fd, "wb") as f:
            f.write(body)
        return _load_polars(path, suffix)
    finally:
        try:
            os.unlink(path)
        except OSError:
            pass


def register_in_duckdb(conn: duckdb.DuckDBPyConnection, df: pl.DataFrame, table: str = "data") -> None:
    """Make a Polars DF queryable as a DuckDB table named `table`."""
    pandas_df = df.to_pandas()  # noqa: F841 — referenced by DuckDB scan
    conn.register(table, pandas_df)


def _json_safe(v: Any) -> Any:
    import datetime
    import decimal

    if v is None:
        return None
    if isinstance(v, (datetime.datetime, datetime.date, datetime.time)):
        return v.isoformat()
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dict):
        return {k: _json_safe(x) for k, x in v.items()}
    if isinstance(v, (list, tuple)):
        return [_json_safe(x) for x in v]
    return v


def infer_schema(df: pl.DataFrame) -> dict[str, Any]:
    columns = []
    for col, dtype in df.schema.items():
        kind = _polars_dtype_kind(dtype)
        columns.append({"name": col, "type": kind, "polars_type": str(dtype)})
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


async def preview_rows(s3_key: str, limit: int = 100) -> list[dict[str, Any]]:
    df = await load_dataset_dataframe(s3_key)
    return [_json_safe(r) for r in df.head(limit).to_dicts()]


async def load_universal(dataset: Any) -> pl.DataFrame:
    """Universal loader — branches on dataset.source_type.

    For files (csv/excel/parquet): downloads from S3 via load_dataset_dataframe.
    For DBs (postgres/mysql): decrypts connection and queries the configured table.
    For REST API: fetches JSON and flattens.
    """
    from app.services import connectors  # local import to avoid module-load cycles
    from app.services.connectors import mysql as mysql_conn
    from app.services.connectors import postgres as pg_conn
    from app.services.connectors import rest_api as api_conn
    from app.utils.encryption import decrypt

    st = dataset.source_type
    if st in ("csv", "xlsx", "xls", "parquet"):
        return await load_dataset_dataframe(dataset.file_path)

    if not dataset.connection:
        raise ValueError(f"Dataset {dataset.id} has no connection config for source_type={st}")

    # Connection JSON has at minimum: {"_encrypted": "<fernet-string>"}
    # which decrypts to the full connection dict (so secrets never sit unencrypted)
    raw_enc = dataset.connection.get("_encrypted")
    if not raw_enc:
        raise ValueError("Connection config missing _encrypted field")
    cfg = _json_loads_safe(decrypt(raw_enc))

    if st == "postgres":
        return await pg_conn.load_table(cfg, cfg["table"])
    if st == "mysql":
        return await mysql_conn.load_table(cfg, cfg["table"])
    if st == "api":
        return await api_conn.load_payload(cfg)
    raise ValueError(f"Unsupported source_type: {st}")


def _json_loads_safe(s: str) -> dict[str, Any]:
    import json
    return json.loads(s)
