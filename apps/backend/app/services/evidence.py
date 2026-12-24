"""Check that the figures in a sentence really appear in query results.

A language model can write "revenue fell 12%" when the data says 18%. Before any
AI-written text is shown, every figure in it is looked up in the results it was
written from, or in simple arithmetic on them (totals, averages, shares, change).
Figures that cannot be found are reported as unsupported.
"""
from __future__ import annotations

import re
from collections.abc import Iterable
from dataclasses import dataclass
from typing import Any, NamedTuple

_MONTHS = (
    r"jan(?:uary)?|feb(?:ruary)?|mar(?:ch)?|apr(?:il)?|may|june?|july?|aug(?:ust)?|"
    r"sep(?:t(?:ember)?)?|oct(?:ober)?|nov(?:ember)?|dec(?:ember)?"
)
# Dates, versions and rankings are labels, not claims about a quantity.
_IGNORE = re.compile(
    rf"\d{{4}}-\d{{1,2}}(?:-\d{{1,2}})?(?:[T ]\d{{2}}:\d{{2}}(?::\d{{2}})?)?"
    rf"|\d{{1,2}}/\d{{1,2}}/\d{{2,4}}"
    rf"|\b(?:{_MONTHS})\.?\s+\d{{1,2}}(?:st|nd|rd|th)?(?:\s*[-–]\s*\d{{1,2}})?(?:,?\s+\d{{4}})?\b"
    rf"|\b\d{{1,2}}(?:st|nd|rd|th)?\s+(?:{_MONTHS})\b(?:,?\s+\d{{4}})?"
    rf"|\b(?:{_MONTHS})\s+\d{{4}}\b"
    r"|\b(?:q[1-4]|h[12]|week|fy|top|bottom|no\.|number)\s*\d+\b"
    r"|\b\d+(?:st|nd|rd|th)\b"
    r"|(?<![$€£¥₹])(?<![$€£¥₹]\s)\b(?:19|20)\d{2}\b(?!\s*(?:units|orders|customers|rows|records|items|%))",
    re.IGNORECASE,
)
_NUMBER = re.compile(
    r"(?P<approx>\b(?:about|around|roughly|nearly|almost|approximately|over|under|more than|less than|just)\s+)?"
    r"(?P<sign>[-−+])?\s?(?P<cur>[$€£¥₹])?\s?"
    r"(?P<num>\d{1,3}(?:,\d{3})+(?:\.\d+)?|\d+(?:\.\d+)?)"
    r"(?P<suffix>\s?(?:%|percent(?:age points?)?\b|pp\b|k\b|m\b|bn\b|b\b|million\b|billion\b|thousand\b|x\b|times\b))?",
    re.IGNORECASE,
)
_SCALE = {"k": 1e3, "thousand": 1e3, "m": 1e6, "million": 1e6, "bn": 1e9, "b": 1e9, "billion": 1e9}
_PERCENT_NAME = re.compile(r"(pct|percent|share|rate|ratio|growth|change|margin)", re.IGNORECASE)


_SHOWN = 200


@dataclass
class Claim:
    text: str
    value: float
    percent: bool
    tolerance: float
    multiple: bool = False  # "5x", "3 times"
    source: str | None = None
    start: int = 0  # where it sits in the text
    end: int = 0
    currency: str = ""

    @property
    def supported(self) -> bool:
        return self.source is not None

    def as_dict(self) -> dict[str, Any]:
        return {"text": self.text, "supported": self.supported, "source": self.source}


@dataclass
class Table:
    """A result set the text is allowed to draw figures from."""

    columns: list[str]
    rows: list[list[Any]]
    name: str = "result"
    # False: only the values themselves count, not totals or shares worked out from them.
    derive: bool = True


def extract_claims(text: str) -> list[Claim]:
    masked = _IGNORE.sub(lambda m: " " * len(m.group()), text)
    claims: list[Claim] = []
    for m in _NUMBER.finditer(masked):
        start = m.start("num")
        if start and (masked[start - 1].isalpha() or masked[start - 1] == "_"):
            continue  # part of a name such as "A1" or "sku_12"
        end = m.end("num")
        suffix = (m["suffix"] or "").strip().lower()
        if not suffix and end < len(masked) and (masked[end].isalpha() or masked[end] == "_"):
            continue
        digits = m["num"].replace(",", "")
        decimals = len(digits.split(".")[1]) if "." in digits else 0
        percent = suffix.startswith(("%", "percent", "pp"))
        multiple = suffix in ("x", "times")
        scale = _SCALE.get(suffix, 1.0)
        value = float(digits) * scale
        # "3 regions", "2 of them": small bare counts read as prose, not figures.
        if not percent and not multiple and not m["cur"] and scale == 1 and decimals == 0 and value <= 12:
            continue
        tolerance = 0.5 * 10**-decimals * scale
        if m["approx"]:
            tolerance = max(tolerance, 0.04 * value)
        begin = m.start("cur") if m["cur"] else start
        claims.append(Claim(
            text[begin : m.end()].strip(), value, percent, tolerance * 1.0001, multiple,
            start=begin, end=m.end(), currency=m["cur"] or "",
        ))
    return claims


def _numeric(v: Any) -> float | None:
    if isinstance(v, bool) or not isinstance(v, (int, float)):
        return None
    return float(v)


class Fact(NamedTuple):
    value: float
    percent: bool | None  # None for a multiple such as 3x
    where: str
    rows: frozenset[int] | None = None  # the rows it uses, None for all of them
    column: int | None = None  # when it is one cell


def facts_in(table: Table) -> Iterable[Fact]:
    """What a sentence about this result may quote."""
    rows = table.rows
    yield Fact(float(len(rows)), False, f"{table.name}: number of rows")
    width = len(table.columns)
    numeric: dict[int, list[float | None]] = {}
    for i, name in enumerate(table.columns):
        values = [_numeric(r[i]) if i < len(r) else None for r in rows]
        present = [v for v in values if v is not None]
        if not present:
            continue
        numeric[i] = values
        as_percent = bool(_PERCENT_NAME.search(name))
        # Every value of a long result would let almost any figure pass, so only the ends of the range count.
        for v, which in ((max(present), "highest"), (min(present), "lowest")) if len(values) > _SHOWN else ():
            at = frozenset(n for n, x in enumerate(values) if x == v)
            yield Fact(v, False, f"{table.name}: {which} {name}", at, i)
            if as_percent:
                yield Fact(v, True, f"{table.name}: {which} {name}", at, i)
        for n, v in enumerate(values[:_SHOWN]):
            if v is None:
                continue
            where, at = f"{table.name}: {name}, row {n + 1}", frozenset({n})
            yield Fact(v, False, where, at, i)
            if as_percent:
                yield Fact(v, True, where, at, i)
                yield Fact(v * 100, True, where, at, i)
        if len(present) < 2 or not table.derive:
            continue
        total = sum(present)
        yield Fact(total, False, f"{table.name}: sum of {name}")
        yield Fact(total / len(present), False, f"{table.name}: average of {name}")
        order = sorted((n for n, v in enumerate(values) if v is not None), key=lambda n: -values[n])  # type: ignore[operator]
        ordered = [values[n] or 0.0 for n in order]
        top = frozenset(order[:2])
        yield Fact(ordered[0] - ordered[1], False, f"{table.name}: gap between the top two {name}", top)
        if ordered[1]:
            yield Fact((ordered[0] / ordered[1] - 1) * 100, True, f"{table.name}: top {name} vs second", top)
            yield Fact(ordered[0] / ordered[1], None, f"{table.name}: top {name} over second", top)
        if ordered[-1]:
            yield Fact(ordered[0] / ordered[-1], None, f"{table.name}: largest {name} over smallest", frozenset({order[0], order[-1]}))
        if total and all(v >= 0 for v in present):
            for n, v in enumerate(values[:50]):
                if v is not None:
                    yield Fact(v / total * 100, True, f"{table.name}: row {n + 1} share of {name}", frozenset({n}))
            for k in (2, 3):
                if len(ordered) > k:
                    at = frozenset(order[:k])
                    yield Fact(sum(ordered[:k]) / total * 100, True, f"{table.name}: top {k} share of {name}", at)
                    yield Fact(sum(ordered[:k]), False, f"{table.name}: top {k} total of {name}", at)
        filled = sorted(order)
        first, last, ends = present[0], present[-1], frozenset({filled[0], filled[-1]})
        yield Fact(last - first, False, f"{table.name}: {name}, first to last", ends)
        if first:
            yield Fact((last / first - 1) * 100, True, f"{table.name}: {name}, first to last change", ends)
            yield Fact(last / first, None, f"{table.name}: {name}, last over first", ends)
        if len(present) >= 3 and present[-2]:
            ends = frozenset(filled[-2:])
            yield Fact(last - present[-2], False, f"{table.name}: {name}, latest step", ends)
            yield Fact((last / present[-2] - 1) * 100, True, f"{table.name}: {name}, latest step change", ends)

    # Differences between two numeric columns of the same row (before vs after).
    pairs = [(a, b) for a in numeric for b in numeric if a < b][:6] if table.derive else []
    for a, b in pairs:
        for n in range(min(len(rows), 20)):
            x, y = numeric[a][n], numeric[b][n]
            if x is None or y is None:
                continue
            where, at = f"{table.name}: {table.columns[a]} vs {table.columns[b]}, row {n + 1}", frozenset({n})
            yield Fact(x - y, False, where, at)
            if y:
                yield Fact((x / y - 1) * 100, True, where, at)
                yield Fact(x / y, None, where, at)
                if width <= 6:
                    yield Fact(x / y * 100, True, where, at)
            if x:
                yield Fact((y / x - 1) * 100, True, where, at)
                yield Fact(y / x, None, where, at)


def matches(claim: Claim, fact: Fact) -> bool:
    # "ordered 3 times" can also be a plain count.
    if fact.percent != claim.percent and not (fact.percent is None and claim.multiple):
        return False
    return abs(abs(fact.value) - claim.value) <= claim.tolerance


def without_names(text: str, tables: list[Table]) -> str:
    """Blank out names from the results that hold digits, such as SO-10001. They are not figures."""
    names = {
        v for t in tables for row in t.rows[:_SHOWN] for v in row
        if isinstance(v, str) and v in text and re.search(r"\d", v) and re.search(r"[^\W\d]", v)
    }
    for name in sorted(names, key=len, reverse=True):
        text = re.sub(rf"(?<!\w){re.escape(name)}(?!\w)", lambda m: "x" * len(m.group()), text)
    return text


def check_text(text: str, tables: list[Table]) -> list[Claim]:
    """Find every figure in `text` and mark where each one comes from."""
    claims = extract_claims(without_names(text, tables))
    if not claims:
        return claims
    facts = [f for t in tables for f in facts_in(t)]
    for claim in claims:
        claim.source = next((f.where for f in facts if matches(claim, f)), None)
    return claims


def unsupported(claims: list[Claim]) -> list[str]:
    return [c.text for c in claims if not c.supported]


_BARE = re.compile(r"(?<![\w.,/-])(\d{4,})(\.\d+)?(?![\w/-]|[.,]\d)")


def tidy_figures(text: str) -> str:
    """424268.1 becomes 424,268. Whole numbers that look like a year are left alone."""

    def show(m: re.Match[str]) -> str:
        whole, decimals = m.group(1), m.group(2)
        if not decimals and len(whole) == 4 and 1900 <= int(whole) <= 2100 or whole.startswith("0"):
            return m.group()
        return f"{float(m.group()):,.0f}"

    return _BARE.sub(show, text)
