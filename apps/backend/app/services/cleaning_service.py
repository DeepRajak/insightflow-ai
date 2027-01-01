"""Cleaning pipeline: normalise names, infer types, drop true duplicates, report problems.

One rule shapes this module: never invent a value. A blank stays blank, because
filling it with a median or a mode would silently change every total computed
from the column. Anything we are unsure about is reported, not "fixed".
"""
from __future__ import annotations

import json
import re
import time
from collections.abc import Iterator
from typing import Any

import polars as pl

from app.utils.text import plural

_NON_WORD = re.compile(r"[^\w]+", re.UNICODE)

# Text people type when they mean "nothing here".
_PLACEHOLDERS = [
    "", "-", "--", "—", "n/a", "na", "#n/a", "nan", "none", "null", "nil",
    "tbd", "unknown", "?", "#div/0!", "#value!", "#ref!", "missing",
]
# Placeholders that are safe to blank in any text column. "unknown" and "na" can
# be real categories, so they only count as blank when a column is numeric/date.
_ALWAYS_BLANK = ["", "#n/a", "nan", "null", "#div/0!", "#value!", "#ref!"]

_NUMERIC_SHARE = 0.95
_DATE_SHARE = 0.90
_SAMPLE = 500
_SLICE = 100_000  # rows converted at a time, so half-converted copies of a long column stay small

_PLAIN_NUM = r"^[-+]?(\d+\.?\d*|\.\d+)([eE][-+]?\d+)?$"
_EU_DECIMAL = r"^[-+]?\d{1,3}(\.\d{3})*,\d{1,2}$|^[-+]?\d+,\d{1,2}$"
_THOUSANDS = r"^[-+]?\d{1,3}(,\d{3})+(\.\d+)?$"

# (format, is_datetime). Order breaks ties: ISO first, then month-first.
_DATE_FORMATS: list[tuple[str, bool]] = [
    ("%Y-%m-%d", False),
    ("%Y/%m/%d", False),
    ("%Y-%m-%d %H:%M:%S", True),
    ("%Y-%m-%dT%H:%M:%S", True),
    ("%Y-%m-%d %H:%M:%S%.f", True),
    ("%Y-%m-%dT%H:%M:%S%.f", True),
    ("%Y-%m-%d %H:%M", True),
    ("%Y-%m-%dT%H:%M", True),
    ("%m/%d/%Y", False),
    ("%d/%m/%Y", False),
    ("%m-%d-%Y", False),
    ("%d-%m-%Y", False),
    ("%d.%m.%Y", False),
    ("%m/%d/%Y %H:%M", True),
    ("%d/%m/%Y %H:%M", True),
    ("%m/%d/%Y %H:%M:%S", True),
    ("%d/%m/%Y %H:%M:%S", True),
    ("%m/%d/%y", False),
    ("%d/%m/%y", False),
    ("%b %d, %Y", False),
    ("%B %d, %Y", False),
    ("%d %b %Y", False),
    ("%d %B %Y", False),
    ("%d-%b-%Y", False),
    ("%d-%b-%y", False),
]
_TWINS = {
    "%m/%d/%Y": "%d/%m/%Y",
    "%m-%d-%Y": "%d-%m-%Y",
    "%m/%d/%Y %H:%M": "%d/%m/%Y %H:%M",
    "%m/%d/%Y %H:%M:%S": "%d/%m/%Y %H:%M:%S",
    "%m/%d/%y": "%d/%m/%y",
}
_TWINS |= {v: k for k, v in _TWINS.items()}

# A time followed by its distance from UTC: "10:00Z", "10:00:00 UTC", "10:00:00+00", "10:00-0830".
_ZONE = r"^(.*\d:\d{2}(?::\d{2}(?:\.\d+)?)?)\s*(?:(?i:Z|UTC|GMT)|([+-]\d{2}):?(\d{2})?)$"

_MONTH = r"(?:0?[1-9]|1[0-2])"
_DAY = r"(?:0?[1-9]|[12]\d|3[01])"
_YEAR = r"(?:19|20)\d{2}"
# Only for telling someone that a column was meant to be dates. Nothing is converted because of it.
_DATE_LIKE = (
    rf"(?i)^{_YEAR}(?:[-/]{_MONTH}(?:[-/]{_DAY})?|\.(?:0[1-9]|1[0-2])\.\d{{2}})(?:\D|$)"
    rf"|^{_DAY}[-/.]{_DAY}[-/.]{_YEAR}(?:\D|$)|^{_DAY}/{_DAY}/\d{{2}}(?:\D|$)"
    r"|^(?:[a-z]{3,9},?\s+)?(?:\d{1,2}(?:st|nd|rd|th)?[\s-]+)?"
    r"(?:jan|feb|mar|apr|may|jun|jul|aug|sep|oct|nov|dec)[a-z]{0,6}[\s,.-]+\d{1,4}(?:\D|$)"
)

_ID_NAME = re.compile(
    r"(^|_)(id|uuid|guid|key|code|sku|number|no|ref|zip|zipcode|postal|postcode|phone|mobile|isbn|ean|upc)$"
)
# Digits with separators that are never a date, and never a quantity.
_CONTACT = re.compile(
    r"(^|_)(zip|zipcode|postal|postcode|phone|mobile|tel|telephone|fax)(_(code|number|no|num))?$"
)
_VERSION = re.compile(r"(^|_)(version|ver|build|release|serial|ssn|iban)$")
NUMERIC_DTYPES = (
    pl.Int8, pl.Int16, pl.Int32, pl.Int64, pl.UInt8, pl.UInt16, pl.UInt32, pl.UInt64,
    pl.Float32, pl.Float64,
)


def is_identifier_name(name: str) -> bool:
    """True when a column name says "label", even if its values are digits."""
    return bool(_ID_NAME.search(name.lower()))


def _normalize_col(name: str) -> str:
    s = _NON_WORD.sub("_", str(name).strip().lower())
    s = re.sub(r"_+", "_", s).strip("_") or "col"
    return f"col_{s}" if s[0].isdigit() else s


def _unique_names(columns: list[str]) -> dict[str, str]:
    """Map each original header to a normalised name, suffixing collisions."""
    taken: set[str] = set()
    out: dict[str, str] = {}
    for original in columns:
        base = _normalize_col(original)
        name, n = base, 2
        while name in taken:
            name, n = f"{base}_{n}", n + 1
        taken.add(name)
        out[original] = name
    return out


def _slices(s: pl.Series) -> Iterator[pl.Series]:
    for start in range(0, len(s), _SLICE):
        yield s.slice(start, _SLICE)


def _real(s: pl.Series) -> pl.Series:
    """The values that are neither blank nor a way of writing "nothing"."""
    return s.filter(~s.str.to_lowercase().is_in(_PLACEHOLDERS))


def _tidy(s: pl.Series) -> pl.Series:
    """Trim the text and blank the values that can only mean "nothing"."""
    def tidy(part: pl.Series) -> pl.Series:
        if part.str.contains("\x00", literal=True).any():  # Postgres refuses this character
            part = part.str.replace_all("\x00", "", literal=True)
        return pl.DataFrame({s.name: part.str.strip_chars()}).select(
            pl.when(~pl.col(s.name).str.to_lowercase().is_in(_ALWAYS_BLANK)).then(pl.col(s.name))
        ).to_series()

    return _joined([s.clear(), *(tidy(part) for part in _slices(s))])


def _joined(parts: list[pl.Series]) -> pl.Series:
    return pl.concat(parts, rechunk=False)


def _bare_number(s: pl.Series) -> pl.Series:
    """Take off currency signs, spaces and percent signs. "(15)" is how accountants write -15."""
    bare = s.str.replace_all(r"[\s$€£¥₹]", "")
    return pl.DataFrame({"x": bare.str.replace_all(r"[()%]", ""), "n": bare.str.contains(r"^\(.*\)$")}).select(
        pl.when(pl.col("n")).then(pl.lit("-") + pl.col("x")).otherwise(pl.col("x"))
    ).to_series()


def _to_number(s: pl.Series, sample: pl.Series, real: int) -> tuple[pl.Series, str] | None:
    """Parse a text column as numbers, or None when it is not one."""
    if sample.str.contains(r"\d").mean() < _NUMERIC_SHARE:  # type: ignore[operator]
        return None
    decimal_commas = percents = 0
    thousands = False
    for part in _slices(s):
        values = _real(part)
        # Leading zeros mean the digits are a label: zip codes, SKUs, account numbers.
        if values.str.contains(r"^0\d+$").any():
            return None
        percents += values.str.contains("%", literal=True).sum()
        bare = _bare_number(values)
        decimal_commas += bare.str.contains(_EU_DECIMAL).sum()
        thousands = thousands or bare.str.contains(_THOUSANDS).any()
    european = decimal_commas >= _NUMERIC_SHARE * real and not thousands

    parsed: list[pl.Series] = []
    unread, whole, largest = 0, True, 0.0
    for part in _slices(s):
        x = pl.col("x")
        plain = (
            x.str.replace_all(".", "", literal=True).str.replace(",", ".", literal=True) if european
            else pl.when(x.str.contains(_THOUSANDS)).then(x.str.replace_all(",", "", literal=True)).otherwise(x)
        )
        text = pl.DataFrame({"x": _bare_number(part)}).select(plain).select(
            pl.when(x.str.contains(_PLAIN_NUM)).then(x)
        ).to_series()
        numbers = text.cast(pl.Float64, strict=False)
        unread += len(_real(part)) - (len(numbers) - numbers.null_count())
        if unread > (1 - _NUMERIC_SHARE) * real:
            return None
        whole = whole and not text.str.contains(r"[.eE]").any()
        largest = max(largest, numbers.abs().max() or 0.0)  # type: ignore[type-var]
        parsed.append(numbers)

    if whole:
        # Beyond 2^53 a float loses digits, which means this is an identifier.
        if largest > 2**53:
            return None
        for i, numbers in enumerate(parsed):
            parsed[i] = numbers.cast(pl.Int64)
    detail = "text → number"
    if percents > 0.5 * real:
        detail = "text → number (percent sign removed, so 12% is stored as 12)"
    return _joined(parsed), detail


def _split_zone(s: pl.Series) -> tuple[pl.Series, pl.Series] | None:
    """(text without its UTC offset, that offset in minutes), or None when no value has one."""
    if not s.str.contains(_ZONE).any():
        return None
    zoned = pl.col("x").str.contains(_ZONE)
    hours = pl.col("x").str.extract(_ZONE, 2)
    minutes = pl.col("x").str.extract(_ZONE, 3).cast(pl.Int32).fill_null(0)
    return pl.DataFrame({"x": s}).select(
        text=pl.when(zoned).then(pl.col("x").str.extract(_ZONE, 1)).otherwise(pl.col("x")),
        offset=pl.when(zoned).then(
            hours.str.strip_prefix("+").cast(pl.Int32).fill_null(0) * 60
            + pl.when(hours.str.starts_with("-")).then(-minutes).otherwise(minutes)
        ),
    ).get_columns()  # type: ignore[return-value]


def _parse_dates(s: pl.Series, fmt: str, with_time: bool) -> pl.Series:
    """Read text in one format. A time with an offset comes back as UTC."""
    return _joined([_parse_slice(part, fmt, with_time) for part in _slices(s)])


def _parse_slice(s: pl.Series, fmt: str, with_time: bool) -> pl.Series:
    split = _split_zone(s) if with_time else None
    parsed = (split[0] if split else s).str.strptime(pl.Datetime("us") if with_time else pl.Date, fmt, strict=False)
    frame = pl.DataFrame({"d": parsed, "o": split[1] if split else pl.zeros(len(s), pl.Int32, eager=True)})
    # "%Y" happily reads "24" as year 24, so discard impossible years. No place is over 14 hours from UTC.
    possible = pl.col("d").dt.year().is_between(1900, 2150) & (pl.col("o").fill_null(0).abs() <= 14 * 60)
    value = pl.col("d") - pl.duration(minutes=pl.col("o").fill_null(0)) if split else pl.col("d")
    return frame.select(pl.when(possible).then(value).alias(s.name)).to_series()


def _to_date(s: pl.Series, sample: pl.Series, real: int) -> tuple[pl.Series, str, list[str]] | None:
    """Parse a text column as dates. Returns (series, detail, warnings)."""
    if sample.str.contains(r"\d.*[-/.\s,].*\d").mean() < _DATE_SHARE:  # type: ignore[operator]
        return None

    hits: list[tuple[int, str, bool]] = []
    for fmt, with_time in _DATE_FORMATS:
        parsed = _parse_slice(sample, fmt, with_time)
        count = len(parsed) - parsed.null_count()
        if count:
            hits.append((count, fmt, with_time))
    if not hits:
        return None
    hits.sort(key=lambda h: -h[0])

    _, best_fmt, best_time = hits[0]
    best = _parse_dates(s, best_fmt, best_time)
    warnings = []
    twin = _TWINS.get(best_fmt)
    if twin:
        other = _parse_dates(s, twin, best_time)
        if other.null_count() < best.null_count():
            best, best_fmt, twin, other = other, twin, best_fmt, best
        elif other.null_count() == best.null_count():
            # Every value reads both ways. File order is the only evidence left.
            if other.is_sorted() and not best.is_sorted():
                best, best_fmt = other, twin
            order = "month first" if best_fmt.startswith("%m") else "day first"
            warnings.append(
                f"Dates could be month-first or day-first. Read as {order}; "
                "check one you recognise."
            )

    # A few rows in another unambiguous format should not be lost.
    if best.null_count() > s.null_count():
        for _, fmt, with_time in hits[1:]:
            if fmt == twin or fmt in _TWINS:
                continue
            extra = _parse_dates(s, fmt, with_time)
            if with_time and best.dtype == pl.Date:
                best = best.cast(pl.Datetime("us"))
            best = pl.DataFrame({"a": best, "b": extra.cast(best.dtype)}).select(
                pl.coalesce("a", "b")
            ).to_series()

    if len(best) - best.null_count() < _DATE_SHARE * real:
        return None

    detail = "text → date"
    if best.dtype != pl.Date:
        zoned = shifted = 0
        for part in _slices(s):
            split = _split_zone(part)
            if split:
                zoned += len(part) - split[1].null_count()
                shifted += int((split[1] != 0).sum())
        if shifted:
            detail = "text → date (converted to UTC, so late or early hours can move to the next or previous day)"
        if 0 < zoned < real:
            warnings.append(f"{plural(real - zoned, 'time')} had no UTC offset while others did, so they were read as UTC.")
    return best, detail, warnings


def _examples(values: pl.Series) -> str:
    # The brackets around the examples are how they are later removed for a private column.
    shown = [v.replace("(", "").replace(")", "")[:40] for v in values.unique(maintain_order=True).head(3).to_list()]
    return "(" + ", ".join(repr(v) for v in shown) + ")"


def _to_text(s: pl.Series) -> pl.Series:
    """Objects and lists from JSON or Parquet, as JSON text."""
    empty = pl.Series(s.name, [], dtype=pl.Utf8)
    return _joined([empty, *(
        pl.Series(s.name, [None if v is None else json.dumps(v, default=str) for v in part.to_series().to_list()], dtype=pl.Utf8)
        for part in s.to_frame().iter_slices(_SLICE // 20)
    )]).alias(s.name)


def _clean_column(s: pl.Series, report: dict[str, Any]) -> pl.Series:
    """Give one column its real type, and note in `report` what was changed or looked wrong."""
    col, actions, warnings = s.name, report["columns_cleaned"], report["warnings"]

    def converted(detail: str) -> None:
        actions.append({"column": col, "action": "type_converted", "detail": detail})

    if s.dtype in (pl.Categorical, pl.Enum, pl.Null):  # Null is what a column without values arrives as
        s = s.cast(pl.Utf8)
    elif s.dtype.is_nested():
        s = _to_text(s)
    elif s.dtype == pl.Decimal:
        return s.cast(pl.Float64)
    elif isinstance(s.dtype, pl.Datetime) and s.dtype.time_zone:
        # One clock for every source. DuckDB would otherwise group days by the server's own time zone.
        if s.dtype.time_zone != "UTC":
            converted(f"times converted from {s.dtype.time_zone} to UTC")
        return s.dt.convert_time_zone("UTC").dt.replace_time_zone(None)
    if s.dtype != pl.Utf8:
        return s

    s = _tidy(s)
    if s.null_count() == len(s):
        if len(s):
            warnings.append(f"{col}: every value is blank.")
        return s
    real, sample = 0, s.clear()
    for part in _slices(s):
        values = _real(part)
        real += len(values)
        if len(sample) < _SAMPLE:
            sample = pl.concat([sample, values.head(_SAMPLE - len(sample))])

    if real:
        contact = _CONTACT.search(col)
        label = contact or _VERSION.search(col) or (
            is_identifier_name(col) and not re.search(r"date|day|time|month", col)
        )
        result: pl.Series | None = None
        date = None if label else _to_date(s, sample, real)
        if date:
            result, detail, notes = date
            warnings += [f"{col}: {note}" for note in notes]
        elif not contact:
            number = _to_number(s, sample, real)
            if number:
                result, detail = number
                shares = {c: s.str.contains(c, literal=True).mean() or 0 for c in "$€£¥₹"}
                signs = [c for c, share in shares.items() if share > 0.01]  # type: ignore[operator]
                if len(signs) > 1:
                    report.setdefault("mixed_currency", {})[col] = signs
                    warnings.append(
                        f"{col}: the amounts are in {' and '.join(signs)}. They were read as plain numbers, so a total "
                        "of this column adds different currencies together."
                    )
                elif signs and shares[signs[0]] > 0.5:  # type: ignore[operator]
                    report["currency"][col] = signs[0]
        if result is not None:
            converted(detail)
            unexpected = _real(s.filter(result.is_null() & s.is_not_null()))
            if len(unexpected):
                warnings.append(
                    f"{col}: {plural(len(unexpected), 'value')} could not be read and left blank {_examples(unexpected)}."
                )
            return result.alias(col)
        if not label and sample.str.contains(_DATE_LIKE).mean() >= 0.5:  # type: ignore[operator]
            warnings.append(
                f"{col}: this looks like a date column, but its dates could not be read, so it stays text and "
                f"cannot be used for trends. Dates written like 2026-03-01 always work {_examples(sample)}."
            )

    if s.head(10_000).n_unique() <= 201:  # 200 labels and blank
        labels = s.drop_nulls().unique()
        lowered = set(labels.str.to_lowercase()) if len(labels) <= 200 else set()
        if lowered and lowered <= {"true", "false"}:
            converted("text → true/false")
            return (s.str.to_lowercase() == "true").alias(col)
        if lowered and len(lowered) < len(labels):
            warnings.append(
                f"{col}: the same label appears with different capitals "
                f"({len(labels)} spellings, {plural(len(lowered), 'label')})."
            )
    return s


def _drop_copies(df: pl.DataFrame, warnings: list[str]) -> tuple[pl.DataFrame, int]:
    """Remove repeated rows when an ID proves they are the same record.

    Identical rows are only proof of a double import when the row carries an ID.
    Two identical "coffee, $4" rows without one are probably two coffees.
    """
    # One number per row takes a fraction of the memory that comparing whole rows does.
    prints = df.hash_rows()
    # Counted in shares: a set of five million numbers would take more than the numbers do.
    shares = len(df) // 500_000 + 1
    copies = len(df) - sum(prints.filter(prints % shares == i).n_unique() for i in range(shares))
    if not copies:
        return df, 0
    if any(is_identifier_name(c) and df[c].n_unique() >= 0.99 * (len(df) - copies) for c in df.columns):
        repeated = prints.is_duplicated()
        # Compare the rows themselves before removing any.
        first = df.filter(repeated).with_columns(pl.arg_where(repeated, eager=True).alias("#")).unique(
            subset=df.columns, keep="first", maintain_order=True
        )["#"]
        kept = df.filter(~repeated | pl.arange(0, len(df), eager=True).is_in(first))
        return kept, len(df) - len(kept)
    warnings.append(
        ("1 row is an exact copy of another. It was kept" if copies == 1
         else f"{copies:,} rows are exact copies of others. They were kept")
        + ", because nothing in the row proves they are the same record."
    )
    return df, 0


def clean_dataframe(df: pl.DataFrame) -> tuple[pl.DataFrame, dict[str, Any]]:
    """Return (cleaned frame, report of everything that was changed or noticed)."""
    return clean_columns(df.get_columns())


def clean_columns(columns: list[pl.Series]) -> tuple[pl.DataFrame, dict[str, Any]]:
    """The same, for a list of columns that is emptied on the way.

    A caller that keeps no other reference to the raw text gets its memory back column by
    column, so the raw and the cleaned copy of a dataset are never both held in full.
    """
    start = time.perf_counter()
    names = _unique_names([s.name for s in columns])
    report: dict[str, Any] = {
        "original_rows": len(columns[0]) if columns else 0,
        "duplicates_removed": 0,
        "engine": "polars",
        "duration_ms": 0,
        "columns_cleaned": [],
        "columns_renamed": {k.replace("\x00", ""): v for k, v in names.items() if k != v},
        "currency": {},
        "warnings": [],
    }
    actions = report["columns_cleaned"]

    cleaned: list[pl.Series] = []
    columns.reverse()
    while columns:
        s = columns.pop()
        cleaned.append(_clean_column(s.alias(names[s.name]), report))
        del s
    df = pl.DataFrame(cleaned)
    del cleaned
    if len(df):
        df, report["duplicates_removed"] = _drop_copies(df, report["warnings"])

    for col in df.columns:
        s = df[col]
        nulls = s.null_count()
        if nulls:
            actions.append({
                "column": col, "action": "blanks_kept",
                "detail": f"{plural(nulls, 'blank value')}, left blank and ignored by totals",
                "nulls_before": nulls, "nulls_after": nulls,
            })
        if s.dtype in NUMERIC_DTYPES and not is_identifier_name(col):
            q1, q3 = s.quantile(0.25), s.quantile(0.75)
            if q1 is None or q3 is None or q3 == q1:
                continue
            iqr = q3 - q1
            count = int(((s < q1 - 3 * iqr) | (s > q3 + 3 * iqr)).sum() or 0)
            if count:
                actions.append({
                    "column": col, "action": "outliers_flagged",
                    "detail": f"{plural(count, 'value')} far outside the usual range (kept)",
                })

    report["duration_ms"] = int((time.perf_counter() - start) * 1000)
    return df, report
