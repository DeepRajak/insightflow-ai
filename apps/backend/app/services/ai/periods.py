"""Which days a result is about, so that half a month is never compared with a whole one.

The first and last day come from the file, cut by the date filters in the SQL. A filter such as
"the 90 days before the latest order" is worked out by the database, not guessed at.
"""
from __future__ import annotations

import re
from collections.abc import Iterator
from dataclasses import dataclass
from datetime import date, datetime, timedelta
from typing import Any

from app.services import query_service
from app.services.profile import period_label

GRAINS = ("day", "week", "month", "quarter", "year")
_TRUNC = re.compile(r"\bdate_trunc\s*\(\s*'(\w+)'", re.IGNORECASE)


# ── Single periods ────────────────────────────────────────────────────


def as_date(value: Any) -> date | None:
    if not isinstance(value, str) or not re.match(r"\d{4}-\d{2}($|-\d{2})", value):
        return None
    try:
        moment = datetime.fromisoformat(value if len(value) > 7 else f"{value}-01")
    except ValueError:
        return None
    return moment.date() if (moment.hour, moment.minute, moment.second) == (0, 0, 0) else None


def grain_of(sql: str, days: list[date]) -> str | None:
    """The period each date stands for: 1 July can be a day, a month or a quarter. None when that is unclear."""
    named = [g.lower() for g in _TRUNC.findall(sql) if g.lower() in GRAINS]
    if len(set(named)) == 1:
        return named[0]
    if not named and len(days) == 1:
        return "day"
    for grain in named or GRAINS:
        starts = grain in ("day", "week") or all(d.day == 1 for d in days)
        if starts and any(following(a, grain) == b for a, b in zip(days, days[1:], strict=False)):
            return grain
    return None


def following(day: date, grain: str) -> date:
    if grain in ("day", "week"):
        return day + timedelta(days=1 if grain == "day" else 7)
    index = day.year * 12 + day.month - 1 + {"month": 1, "quarter": 3, "year": 12}[grain]
    return date(index // 12, index % 12 + 1, 1)


def _starts(day: date, grain: str) -> bool:
    return {
        "day": True, "week": day.weekday() == 0, "month": day.day == 1,
        "quarter": day.day == 1 and day.month % 3 == 1, "year": (day.month, day.day) == (1, 1),
    }[grain]


def name(day: date, grain: str) -> str:
    if grain == "week":
        return f"the {period_label(day, 'week')}"
    return {
        "day": f"{day.day} {day:%B %Y}", "month": f"{day:%B %Y}",
        "quarter": f"Q{(day.month - 1) // 3 + 1} {day.year}", "year": f"{day.year}",
    }[grain]


def is_part(day: date, grain: str, first: date, last: date) -> bool:
    """Whether the data starts after this period does, or stops before it ends."""
    if grain == "day":
        return False
    spare = timedelta(days=1 if grain == "week" else 3)  # shops close on Sundays and holidays
    end = following(day, grain)
    return day + spare < first < end or day <= last < end - timedelta(days=1) - spare


def _start_of(day: date, grain: str) -> date:
    return {
        "week": day - timedelta(days=day.weekday()), "month": day.replace(day=1),
        "quarter": date(day.year, (day.month - 1) // 3 * 3 + 1, 1), "year": date(day.year, 1, 1),
    }[grain]


def last_finished(latest: date) -> dict[str, tuple[date, date]]:
    """What "last week", "last month" and so on mean: the newest one that is over, with its first and last day."""
    found = {}
    for grain in ("week", "month", "quarter", "year"):
        start = _start_of(latest, grain)
        if is_part(start, grain, start, latest):
            start = _start_of(start - timedelta(days=1), grain)
        found[grain] = (start, following(start, grain) - timedelta(days=1))
    return found


def not_whole(days: list[date], grain: str, *, left_out: bool = False) -> str:
    """May and December 2026 are not whole months, so they are left out."""
    names = [name(d, grain) for d in days]
    if len(days) > 1:
        if grain != "year" and days[0].year == days[-1].year:
            names = [*(n.removesuffix(f" {days[0].year}") for n in names[:-1]), names[-1]]
        if grain == "week":
            names = [names[0].replace("the week", "the weeks", 1), *(n.removeprefix("the week of ") for n in names[1:])]
    text = " and ".join(names)
    end = f"are not whole {grain}s" if len(days) > 1 else f"is not a whole {grain}"
    why = f", so {'they are' if len(days) > 1 else 'it is'} left out" if left_out else ""
    return f"{text[:1].upper()}{text[1:]} {end}{why}."


# ── The periods in a result ───────────────────────────────────────────


@dataclass(frozen=True)
class Parts:
    """The periods of a result that the data covers only partly."""

    column: int  # where the periods are
    grain: str
    cells: dict[str, date]  # as they stand in the result
    whole: int  # how many of the others there are

    def rows_without(self, rows: list[list[Any]]) -> list[list[Any]]:
        return [r for r in rows if r[self.column] not in self.cells]

    def asked_about(self, question: str) -> bool:
        """"How is December going?" cannot be answered without December."""
        words = {w for d in self.cells.values() for w in (
            {f"{d:%B}", f"{d:%b}"} if self.grain == "month" else {name(d, self.grain).split()[0]}
        ) if self.grain in ("month", "quarter", "year")}
        named = "|".join(map(re.escape, words)) or "(?!)"
        return bool(re.search(
            rf"\b({named}|this {self.grain}|current {self.grain}|so far|to date)\b", question, re.IGNORECASE
        ))

    def sentence(self, *, left_out: bool = False) -> str:
        return not_whole(sorted(self.cells.values()), self.grain, left_out=left_out)

    def as_list(self) -> list[dict[str, str]]:
        return [{"value": cell, "label": name(day, self.grain)} for cell, day in sorted(self.cells.items())]


def period_column(sql: str, rows: list[list[Any]]) -> tuple[int, str, dict[str, date]] | None:
    """The column that holds weeks or longer periods, their length, and its different values."""
    for i in range(len(rows[0]) if rows else 0):
        cells = [r[i] for r in rows if r[i] is not None]
        found = {c: d for c in cells if (d := as_date(c))}
        if not found or any(not isinstance(c, str) or c not in found for c in cells):
            continue
        grain = grain_of(sql, sorted(found.values()))
        if grain and grain != "day" and all(_starts(d, grain) for d in found.values()):
            return i, grain, found
    return None


def parts(sql: str, rows: list[list[Any]], covers: tuple[date, date] | None) -> Parts | None:
    """The periods that are not whole, or None when all are, or when that cannot be told."""
    found = period_column(sql, rows) if covers else None
    if not found or not covers:
        return None
    column, grain, days = found
    cells = {c: d for c, d in days.items() if is_part(d, grain, *covers)}
    return Parts(column, grain, cells, len(days) - len(cells)) if cells else None


# ── The days behind a query ───────────────────────────────────────────


@dataclass(frozen=True)
class Covers:
    first: date
    last: date
    chosen: bool = False  # by a filter that was understood in full, so the result can be named after it

    @property
    def days(self) -> tuple[date, date]:
        return self.first, self.last

    @property
    def phrase(self) -> str:
        return _between(self.first, self.last) if self.chosen else ""

    def as_dict(self) -> dict[str, Any]:
        """How it is kept with an answer."""
        return {"first": self.first.isoformat(), "last": self.last.isoformat(), "chosen": self.chosen}

    @classmethod
    def from_dict(cls, kept: dict[str, Any] | None) -> Covers | None:
        return cls(date.fromisoformat(kept["first"]), date.fromisoformat(kept["last"]), kept["chosen"]) if kept else None


def _between(first: date, last: date) -> str:
    """in November 2026, on 3 March 2026, from 24 September to 23 December 2026."""
    if first == last:
        return f"on {name(first, 'day')}"
    after = last + timedelta(days=1)
    for grain in ("month", "quarter", "year"):
        if _starts(first, grain) and following(first, grain) == after:
            return f"in {name(first, grain)}"
    start = f"{first.day} {first:%B %Y}"
    if first.day == 1 and after.day == 1:
        start, end = f"{first:%B %Y}", f"{last:%B %Y}"
    else:
        end = name(last, "day")
        if (first.year, first.month) == (last.year, last.month):
            return f"from {first.day} to {end}"
    return f"from {start.removesuffix(f' {last.year}')} to {end}"


_TOKEN = re.compile(r"""'(?:[^']|'')*'|"(?:[^"]|"")*"|[A-Za-z_]\w*|.""", re.DOTALL)
_AFTER_WHERE = {"group", "order", "having", "qualify", "limit", "offset", "window", "union", "except", "intersect"}
_CONSTANT = re.compile(
    r"^(?:(?:date|timestamp)\s*)?'(\d{4}-\d{2}-\d{2})(?:[ T][\d:.]+)?'(?:::\w+)?$", re.IGNORECASE
)
_CALENDAR = re.compile(r"\b(year|quarter|month|extract|date_part|datepart|strftime|monthname)\s*\(|\bis\s+not\s+null\b", re.IGNORECASE)
_MOVING = re.compile(r"\b(interval|current_date|now|today|date_add|date_sub|date_diff|datediff|day|dayofmonth)\b", re.IGNORECASE)


def _tokens(sql: str) -> Iterator[tuple[str, int, int, int]]:
    """(lower-case text, start, end, depth in brackets)"""
    depth = 0
    for m in _TOKEN.finditer(sql):
        depth -= m.group() == ")"
        yield m.group().lower(), m.start(), m.end(), depth
        depth += m.group() == "("


def _filters(sql: str) -> list[str]:
    """The text after each WHERE. One inside another belongs to the other."""
    found, start, level = [], None, 0
    for word, at, end, depth in _tokens(sql):
        if start is None:
            if word == "where":
                start, level = end, depth
        elif depth < level or depth == level and word in _AFTER_WHERE:
            found.append(sql[start:at])
            start = None
    return found if start is None else [*found, sql[start:]]


def _conditions(text: str) -> list[str] | None:
    """What has to be true at the same time. None when some of it is a choice between two things."""
    text = text.strip()
    while text.startswith("(") and next((e for w, _, e, d in _tokens(text) if w == ")" and d == 0), 0) == len(text):
        text = text[1:-1].strip()
    out, start, between = [], 0, False
    for word, at, end, depth in _tokens(text):
        if depth:
            continue
        if word == "or":
            return None
        if word == "between":
            between = True
        elif word == "and" and between:
            between = False
        elif word == "and":
            out.append(text[start:at])
            start = end
    # A choice within one part leaves the others readable.
    return [c for part in (*out, text[start:]) for c in _conditions(part) or [part.strip()]] if out else [text]


def _bounds(condition: str, column: str) -> list[tuple[str, str, str]] | None:
    """[(comparison, value, unit)] of one condition on the date, or None when it is written another way."""
    raw = rf'(?:\w+\.)?(?:"{re.escape(column)}"|{re.escape(column)})(?:::\w+)?'
    day = rf"(?:{raw}|cast\(\s*{raw}\s+as\s+\w+\s*\)|date\(\s*{raw}\s*\))"
    trunc = rf"date_trunc\(\s*'(?P<unit>\w+)'\s*,\s*{day}\s*\)(?:::\w+)?"
    subject = rf"(?:{trunc}|cast\(\s*{trunc.replace('unit', 'unit2')}\s+as\s+\w+\s*\)|{day})"
    flags = re.IGNORECASE | re.DOTALL
    if m := re.match(rf"^{subject}\s*(?P<sign>>=|<=|>|<|=)\s*(?P<value>.+)$", condition.strip(), flags):
        found = [(m["sign"], m["value"])]
    elif m := re.match(rf"^{subject}\s+between\s+(?P<low>.+?)\s+and\s+(?P<high>.+)$", condition.strip(), flags):
        found = [(">=", m["low"]), ("<=", m["high"])]
    else:
        return None
    unit = (m["unit"] or m["unit2"] or "day").lower()
    return [(sign, value.strip(), unit) for sign, value in found] if unit in GRAINS else None


async def _worked_out(dataset: Any, values: list[str]) -> list[date] | None:
    """The day each value stands for."""
    known = {v: date.fromisoformat(m[1]) for v in values if (m := _CONSTANT.match(v))}
    asked = [v for v in dict.fromkeys(values) if v not in known]
    if asked:
        sql = "SELECT " + ", ".join(f"CAST(({v}) AS DATE) AS d{i}" for i, v in enumerate(asked))
        try:
            row = (await query_service.run_untrusted_sql(dataset, sql)).rows[0]
        except query_service.QueryError:
            return None
        if None in row:
            return None
        known |= {v: date.fromisoformat(day) for v, day in zip(asked, row, strict=True)}
    return [known[v] for v in values]


async def covered(dataset: Any, sql: str) -> Covers | None:
    """The first and last day behind a result. None when that cannot be told from the query."""
    bare = re.sub(r"\b(date|timestamp)\s*(?='|\()|'(?:[^']|'')*'", " ", sql, flags=re.IGNORECASE)
    found = [
        c for c in (dataset.eda_report or {}).get("columns", [])
        if c.get("date_min") and re.search(rf"\b{re.escape(c['name'])}\b", bare, re.IGNORECASE)
    ]
    if len(found) != 1:
        return None
    column = found[0]["name"]
    first, last = (date.fromisoformat(found[0][k][:10]) for k in ("date_min", "date_max"))

    on_date = [f for f in _filters(sql) if re.search(rf"\b{re.escape(column)}\b", f, re.IGNORECASE)]
    if not on_date:
        return Covers(first, last)
    if len(on_date) > 1:
        return None  # one period in one place, another in the next
    understood, bounds = True, []
    for condition in _conditions(on_date[0]) or on_date:
        if not re.search(rf"\b{re.escape(column)}\b", condition, re.IGNORECASE):
            continue
        read = _bounds(condition, column)
        if read is not None:
            bounds += read
        elif _MOVING.search(condition) or not _CALENDAR.search(condition):
            return None
        else:
            understood = understood and bool(re.search(r"\bis\s+not\s+null\b", condition, re.IGNORECASE))
    days = await _worked_out(dataset, [value for _, value, _ in bounds])
    if days is None:
        return None
    for (sign, _, unit), day in zip(bounds, days, strict=True):
        if sign in (">=", "="):
            first = max(first, day)
        if sign == ">":
            first = max(first, following(day, unit))
        if sign in ("<=", "="):
            last = min(last, following(day, unit) - timedelta(days=1))
        if sign == "<":
            last = min(last, day - timedelta(days=1))
    if first > last:
        return None
    # More than one pass over the table, such as a share of everything, is not about this period alone.
    outside = sql.replace(on_date[0], " ")
    once = len(re.findall(r'\bfrom\s+"?data\b', outside, re.IGNORECASE)) == 1
    return Covers(first, last, chosen=understood and bool(bounds) and once)
