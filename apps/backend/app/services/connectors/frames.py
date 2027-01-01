"""Turn rows from a database or an API into a Polars frame, whatever types they arrive as."""
from __future__ import annotations

import datetime as dt
import decimal
import json
from collections.abc import Sequence
from typing import Any

import polars as pl

from app.services import file_limits

_TYPES: dict[type, Any] = {
    bool: pl.Boolean, int: pl.Int64, float: pl.Float64, str: pl.Utf8,
    dt.datetime: pl.Datetime("us"), dt.date: pl.Date, dt.time: pl.Time,
}
_MOST_ROWS = 5_000
_GROWTH = 10  # the first row can be empty and the next ones long, so a batch is never far larger than the last
_BATCH_BYTES = 4_000_000


def _plain(v: Any) -> Any:
    if isinstance(v, decimal.Decimal):
        return float(v)
    if isinstance(v, dt.datetime) and v.tzinfo:
        return v.astimezone(dt.UTC).replace(tzinfo=None)
    if v is None or type(v) in _TYPES:
        return v
    if isinstance(v, (dict, list, tuple)):
        return json.dumps(v, default=str)
    if isinstance(v, (bytes, bytearray)):
        return v.hex()
    return str(v)  # UUID, ranges, network addresses, intervals


def _text(v: Any) -> str | None:
    if isinstance(v, str):  # JSON can hold half of an emoji, which nothing else takes for text
        return v.encode("utf-8", "replace").decode()
    return v if v is None else json.dumps(v) if isinstance(v, bool) else str(v)


def to_column(name: str, values: Sequence[Any]) -> pl.Series:
    """One column. Values of several types become text, so none of them is lost."""
    plain = [_plain(v) for v in values]
    kinds = {type(v) for v in plain if v is not None}
    if not kinds:
        return pl.Series(name, plain, dtype=pl.Null)
    if kinds == {int, float}:
        kinds = {float}
    if len(kinds) == 1:
        try:
            return pl.Series(name, plain, dtype=_TYPES[kinds.pop()])
        except (OverflowError, TypeError, UnicodeError, pl.exceptions.PolarsError):  # such as a number beyond 64 bits
            pass
    return pl.Series(name, [_text(v) for v in plain], dtype=pl.Utf8)


def rows_to_frame(rows: Sequence[Sequence[Any]], columns: list[str]) -> pl.DataFrame:
    values = zip(*rows, strict=True) if rows else ([] for _ in columns)
    return pl.DataFrame([to_column(c, v) for c, v in zip(columns, values, strict=True)])


def fetch(cursor: Any, columns: list[str], limit: int) -> pl.DataFrame:
    """Read up to `limit` rows from an open cursor, never holding more than one batch as Python objects."""
    file_limits.check_cells(0, len(columns))
    frames: list[pl.DataFrame] = []
    count = size = 0
    batch = 1  # until it shows how wide a row is: one can hold many megabytes
    while count < limit:
        rows = cursor.fetchmany(min(batch, limit - count))
        if not rows:
            break
        frame = rows_to_frame(rows, columns)
        frames.append(frame)
        count += len(rows)
        size += frame.estimated_size()
        file_limits.check_unpacked(size, "Connect a view with fewer rows, or without the long text.")
        width = max(size / count, frame.estimated_size() / len(rows), 1)
        batch = max(1, min(_MOST_ROWS, batch * _GROWTH, int(_BATCH_BYTES / width)))
    return _stack(frames) if frames else rows_to_frame([], columns)


def _stack(frames: list[pl.DataFrame]) -> pl.DataFrame:
    """Join batches. A column whose type changed between batches becomes text."""
    casts = []
    for name in frames[0].columns:
        kinds = {f.schema[name] for f in frames} - {pl.Null()}
        if len(kinds) > 1 and kinds != {pl.Int64(), pl.Float64()}:
            casts.append(pl.col(name).cast(pl.Utf8))
    if casts:
        frames = [f.with_columns(casts) for f in frames]
    return pl.concat(frames, how="vertical_relaxed", rechunk=False)
