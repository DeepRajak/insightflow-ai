"""The investigation engine. Pure SQL and arithmetic, no language model.

Given a measure and a period it finds the change, splits it across every
dimension, drills into the segment that carries most of it, then runs checks
that try to overturn the finding. Each number is stored beside the query that
produced it, and that query runs exactly as shown. Every query is kept, also those
that led nowhere: `used` says whether the write-up rests on it.

Wording matters here: a segment "accounts for" part of a change. That is an
arithmetic fact. Whether it caused the change is not something this can know.
"""
from __future__ import annotations

import math
from collections.abc import Awaitable, Callable
from dataclasses import dataclass, field, replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from app.services import anomaly
from app.services.investigation import alternatives, places
from app.services.profile import (
    Grain,
    Measure,
    Profile,
    choose_grain,
    humanise,
    lit,
    period_label,
    period_start,
    quote,
    shift,
)
from app.services.query_service import QueryResult

Runner = Callable[[str], Awaitable[QueryResult]]
Progress = Callable[[str, str], Awaitable[None]]

BLANK = "(blank)"
MAX_DIMENSIONS = 8
MAX_SEGMENTS = 200
_SHOWN = 8
KEPT_ROWS, GLANCE_ROWS = 60, 10  # rows stored of a result the write-up rests on, and of any other
CONCENTRATED = 0.15  # how far beyond its size a segment must carry the change to be worth naming
ONE_RECORD = 0.6  # of what a place is off by, for a single record to be the whole story
_LATER = 6  # periods after the one in question that the chart still shows


class CannotInvestigate(Exception):
    """The table cannot support this investigation. The message is shown as is."""


@dataclass
class Window:
    start: date
    end: date  # exclusive
    label: str

    @property
    def phrase(self) -> str:
        """The label as it reads inside a sentence."""
        return f"the {self.label}" if self.label.startswith("week") else self.label

    def as_dict(self) -> dict[str, str]:
        return {"phrase": self.phrase, "start": self.start.isoformat(), "end": self.end.isoformat(), "label": self.label}


@dataclass
class Evidence:
    id: str
    title: str
    sql: str
    columns: list[str]
    rows: list[list[Any]]
    used: bool = True

    def as_dict(self) -> dict[str, Any]:
        most = KEPT_ROWS if self.used else GLANCE_ROWS
        cut = f" (first {most} of {len(self.rows)} rows)" if len(self.rows) > most else ""
        return {
            "id": self.id, "title": f"{self.title}{cut}", "sql": self.sql,
            "columns": self.columns, "rows": self.rows[:most], "used": self.used,
        }


@dataclass
class Scope:
    measure: Measure
    time_column: str
    grain: Grain
    current: Window
    baseline: Window
    compare_to: str = "previous"
    filters: list[tuple[str, str]] = field(default_factory=list)
    unfinished: bool = False  # the person asked for a period that is still filling up
    chosen: bool = False  # the person asked for this period, and did not get the newest whole one


def _to_date(v: Any) -> date:
    if isinstance(v, datetime):
        return v.date()
    if isinstance(v, date):
        return v
    return date.fromisoformat(str(v)[:10])


def _num(v: Any) -> float:
    return float(v) if v is not None else 0.0


def _pct(current: float, baseline: float) -> float | None:
    return (current - baseline) / abs(baseline) * 100 if baseline else None


def is_complete(last_day: date, period_end: date, typical_gap: int) -> bool:
    """Has the period finished, given how often this data normally arrives?"""
    return last_day + timedelta(days=max(1, typical_gap)) >= period_end


def whole_periods(first: date, last: date, grain: Grain) -> int:
    """How many whole days, weeks or months fit from the first day to the last, both counted."""
    end = last + timedelta(days=1)
    if grain == "month":
        return (end.year - first.year) * 12 + end.month - first.month - (end.day < first.day)
    return (end - first).days // (7 if grain == "week" else 1)


_POINTERS = ("evidence",)  # keys of a result that name a query


def _renumber(value: Any, new_ids: dict[str, str]) -> Any:
    """Copy a result with its evidence ids replaced."""
    if isinstance(value, dict):
        return {
            k: new_ids.get(v, v) if k in _POINTERS and isinstance(v, str) else _renumber(v, new_ids)
            for k, v in value.items()
        }
    if isinstance(value, list):
        return [_renumber(v, new_ids) for v in value]
    return value


def _cited(value: Any) -> set[str]:
    """The ids of every query that some part of a result rests on."""
    if isinstance(value, dict):
        own = {v for k, v in value.items() if k in _POINTERS and isinstance(v, str)}
        return own.union(*map(_cited, value.values()))
    return set().union(*map(_cited, value)) if isinstance(value, list) else set()


def checks_that_can_lower(checks: list[dict[str, Any]]) -> int:
    """How many of these could have lowered the grade, had they come out badly.

    A question that could not be answered cannot, and neither can one that only adds to the story.
    """
    return sum(c.get("can_lower", c["status"] in ("pass", "warn")) for c in checks)


class Investigator:
    def __init__(self, run: Runner, profile: Profile, progress: Progress | None = None, *, live: bool = False):
        self._run_sql = run
        self.profile = profile
        self._live = live  # a connected source, where the day it was loaded on is only partly in
        self.loaded: datetime | None = None  # when that was; now, unless the caller knows better
        self._progress = progress
        self.evidence: list[Evidence] = []
        self._next_id = 1
        self._calendar: tuple[date, date, int] | None = None
        self._calendar_from: Evidence | None = None

    async def _step(self, key: str, text: str) -> None:
        if self._progress:
            await self._progress(key, text)

    async def query(self, title: str, sql: str) -> Evidence:
        res = await self._run_sql(sql)
        ev = Evidence(f"E{self._next_id}", title, sql, res.columns, res.rows)
        self._next_id += 1
        self.evidence.append(ev)
        return ev

    # ── Scope ─────────────────────────────────────────────────────────

    def _finished(self, last_day: date, period_end: date, typical_gap: int) -> bool:
        loaded_on = (self.loaded or datetime.now(UTC)).date()
        if self._live and last_day >= loaded_on:
            last_day = loaded_on - timedelta(days=1)
        return is_complete(last_day, period_end, typical_gap)

    @property
    def calendar_seen(self) -> tuple[date, date, int]:
        """The calendar worked out while choosing the scope."""
        if self._calendar is None:
            raise RuntimeError("resolve_scope has not run")
        return self._calendar

    async def calendar(self, time_column: str) -> tuple[date, date, int]:
        """First day, last day, and the usual number of days between records."""
        t = quote(time_column)
        ev = self._calendar_from = await self.query(
            "First and last day with data, and the usual gap between days",
            f"WITH d AS (\n  SELECT DISTINCT CAST({t} AS DATE) AS day FROM data WHERE {t} IS NOT NULL\n), "
            "g AS (\n  SELECT day, day - LAG(day) OVER (ORDER BY day) AS gap FROM d\n)\n"
            "SELECT MIN(day) AS first_day, MAX(day) AS last_day, COALESCE(MEDIAN(gap), 1) AS usual_gap FROM g",
        )
        first, last, gap = ev.rows[0]
        if first is None:
            raise CannotInvestigate(f"The column {time_column} has no dates in it.")
        return _to_date(first), _to_date(last), max(1, round(float(gap)))

    async def resolve_scope(
        self,
        *,
        metric: str | None = None,
        time_column: str | None = None,
        grain: Grain | None = None,
        period: date | None = None,
        compare_to: str = "previous",
    ) -> tuple[Scope, bool]:
        """Pick sensible defaults. Returns (scope, was a partial period left out)."""
        if not self.profile.time_columns:
            raise CannotInvestigate(
                "This dataset has no date column, so there is no change over time to investigate."
            )
        measure = self.profile.measure(metric)
        if measure is None:
            known = ", ".join(m.label for m in self.profile.measures)
            raise CannotInvestigate(f"There is no measure called {metric!r}. Available: {known}.")
        time_column = time_column or self.profile.time_columns[0]
        if time_column not in self.profile.time_columns:
            raise CannotInvestigate(f"{time_column!r} is not a date column in this dataset.")

        first, last, gap = self._calendar = await self.calendar(time_column)
        grain = grain or choose_grain(first, last, gap)
        partial = False
        if period:
            start = period_start(period, grain)
        else:
            start = period_start(last, grain)
            if not self._finished(last, shift(start, grain, 1), gap):
                start, partial = shift(start, grain, -1), True
        if start < period_start(first, grain) or start > last:
            raise CannotInvestigate("That period is outside the dates in this dataset.")

        back = {"day": 364, "week": 52, "month": 12}[grain] if compare_to == "year_ago" else 1
        base = shift(start, grain, -back)
        if base < period_start(first, grain):
            raise CannotInvestigate(
                f"There is nothing to compare with: the data starts on {first:%d %b %Y}. "
                "At least two full periods are needed."
            )

        def window(s: date) -> Window:
            return Window(s, shift(s, grain, 1), period_label(s, grain))

        unfinished = not self._finished(last, shift(start, grain, 1), gap)
        return Scope(
            measure, time_column, grain, window(start), window(base), compare_to,
            unfinished=unfinished, chosen=period is not None,
        ), partial

    # ── SQL fragments ─────────────────────────────────────────────────

    @staticmethod
    def _within(scope: Scope, w: Window) -> str:
        t = quote(scope.time_column)
        return f"{t} >= {lit(w.start)} AND {t} < {lit(w.end)}"

    @staticmethod
    def filters_sql(filters: list[tuple[str, str]]) -> str:
        parts = []
        for dim, value in filters:
            col = quote(dim)
            parts.append(f"{col} IS NULL" if value == BLANK else f"CAST({col} AS VARCHAR) = {lit(value)}")
        return "".join(f" AND {p}" for p in parts)

    def _windowed(self, expr: str, scope: Scope, w: Window) -> str:
        return f"{expr} FILTER (WHERE {self._within(scope, w)})"

    def _either(self, scope: Scope) -> str:
        return f"(({self._within(scope, scope.current)}) OR ({self._within(scope, scope.baseline)}))"

    # ── Findings ──────────────────────────────────────────────────────

    @staticmethod
    def even(scope: Scope, period: str, value: float) -> float:
        """A monthly total as if that month had the days of the current one. February is not a bad month."""
        if scope.grain != "month" or scope.measure.kind != "sum":
            return value
        start = _to_date(period)
        return value * (scope.current.end - scope.current.start).days / (shift(start, "month", 1) - start).days

    async def series(self, scope: Scope, periods: int = 60) -> list[dict[str, Any]]:
        """The periods up to the one in question, and a few after it. Counted from there and not from
        the newest, or a period long ago would seem to have no history."""
        t = quote(scope.time_column)
        until = shift(scope.current.start, scope.grain, 1 + _LATER)
        where = " within " + " / ".join(v for _, v in scope.filters) if scope.filters else ""
        ev = await self.query(
            f"{scope.measure.label} by {scope.grain}{where}",
            f"SELECT CAST(date_trunc('{scope.grain}', {t}) AS DATE) AS period, "
            f"{scope.measure.expression} AS value\nFROM data\nWHERE {t} < {lit(until)}"
            f"{self.filters_sql(scope.filters)}\nGROUP BY 1\nORDER BY 1 DESC\nLIMIT {periods}",
        )
        ev.rows.reverse()
        found = {str(r[0])[:10]: r[1] for r in ev.rows}
        if not found:
            return []
        # A period with no records is a real zero for a total, and no value for an average.
        day, last = _to_date(min(found)), _to_date(max(found))
        empty = None if scope.measure.denominator else 0
        points = []
        while day <= last:
            points.append({"period": day.isoformat(), "value": found.get(day.isoformat(), empty)})
            day = shift(day, scope.grain, 1)
        if self._calendar and not self._finished(self._calendar[1], day, self._calendar[2]):
            points[-1]["unfinished"] = True  # so a chart does not draw it as a collapse
        return points[-periods:]

    async def headline(self, scope: Scope) -> dict[str, Any]:
        m = scope.measure
        parts = [("current", scope.current), ("baseline", scope.baseline)]
        select = ",\n  ".join(
            (m.ratio(self._windowed(m.numerator, scope, w), self._windowed(m.denominator, scope, w))
             if m.denominator else self._windowed(m.numerator, scope, w))
            + f" AS {name}"
            for name, w in parts
        )
        ev = await self.query(
            f"{m.label}: {scope.current.label} against {scope.baseline.label}",
            f"SELECT\n  {select}\nFROM data\nWHERE {self._either(scope)}{self.filters_sql(scope.filters)}",
        )
        current, baseline = ev.rows[0]
        if current is None and baseline is None:
            raise CannotInvestigate("Neither period has any data for this measure.")
        if m.denominator and (current is None or baseline is None):
            empty = scope.current if current is None else scope.baseline
            raise CannotInvestigate(
                f"There are no records for {m.label.lower()} in {empty.phrase}, so there is nothing to compare."
            )
        c, b = _num(current), _num(baseline)
        if math.isclose(c, b, rel_tol=1e-9):
            c = b  # the same amounts added up in another order differ in the last digit
        return {
            "current": c, "baseline": b, "change": c - b, "change_pct": _pct(c, b),
            "direction": "up" if c > b else "down" if c < b else "flat", "evidence": ev.id,
        }

    async def split(
        self, scope: Scope, dimension: str, total_change: float, title: str | None = None, named: str | None = None
    ) -> dict[str, Any] | None:
        """Share a change out across one dimension. Contributions add up to it exactly.

        `named` is a segment that is always among those shown.
        """
        m, d = scope.measure, quote(dimension)
        cur, base = scope.current, scope.baseline
        fields = [
            f"{self._windowed(m.numerator, scope, cur)} AS current_{'sum' if m.denominator else 'value'}",
            f"{self._windowed(m.numerator, scope, base)} AS baseline_{'sum' if m.denominator else 'value'}",
        ]
        if m.denominator:
            fields += [
                f"{self._windowed(m.denominator, scope, cur)} AS current_count",
                f"{self._windowed(m.denominator, scope, base)} AS baseline_count",
            ]
        ev = await self.query(
            title or f"{m.label} by {humanise(dimension).lower()}",
            f"SELECT COALESCE(CAST({d} AS VARCHAR), {lit(BLANK)}) AS {d},\n  "
            + ",\n  ".join(fields)
            + f"\nFROM data\nWHERE {self._either(scope)}{self.filters_sql(scope.filters)}"
            + f"\nGROUP BY 1\nORDER BY 2 DESC NULLS LAST\nLIMIT {MAX_SEGMENTS + 1}",
        )
        if not 2 <= len(ev.rows) <= MAX_SEGMENTS:
            return None

        segments = (
            self._ratio_segments(ev.rows, m.scale) if m.denominator else self._sum_segments(ev.rows)
        )
        segments.sort(key=lambda s: -abs(s["contribution"]))
        gross = sum(abs(s["contribution"]) for s in segments)
        for s in segments:
            s["share"] = s["contribution"] / total_change * 100 if total_change else None
        top = segments[0]
        # How much the change concentrates in one place, beyond what that
        # segment's size alone would predict. Zero means "spread evenly".
        score = 0.0
        if total_change and gross and top["contribution"] * total_change > 0:
            carried = min(top["contribution"] / total_change, 1.0)
            score = min(carried, abs(top["contribution"]) / gross) - top["weight"]
        overlap = not m.adds_up
        at = next((i for i, s in enumerate(segments) if s["segment"] == named), 0)
        if at >= _SHOWN:
            segments.insert(_SHOWN - 1, segments.pop(at))
        return {
            "dimension": dimension, "label": humanise(dimension), "evidence": ev.id,
            "segments": segments[:_SHOWN], "segment_count": len(segments),
            "other": sum(s["contribution"] for s in segments[_SHOWN:]),
            "score": round(0.0 if overlap else score, 4), "overlapping": overlap,
        }

    @staticmethod
    def _sum_segments(rows: list[list[Any]]) -> list[dict[str, Any]]:
        base_total = sum(abs(_num(r[2])) for r in rows) or 1.0
        return [
            {
                "segment": r[0], "current": _num(r[1]), "baseline": _num(r[2]),
                "change": _num(r[1]) - _num(r[2]), "change_pct": _pct(_num(r[1]), _num(r[2])),
                "contribution": _num(r[1]) - _num(r[2]), "weight": abs(_num(r[2])) / base_total,
            }
            for r in rows
        ]

    @staticmethod
    def _ratio_segments(rows: list[list[Any]], scale: float = 1.0) -> list[dict[str, Any]]:
        """Split a change in an average into "the segment itself moved" and "the mix moved"."""
        n1, n0 = sum(_num(r[3]) for r in rows), sum(_num(r[4]) for r in rows)
        overall0 = scale * sum(_num(r[2]) for r in rows) / n0 if n0 else 0.0
        out = []
        for r in rows:
            c_sum, b_sum, c_n, b_n = (_num(v) for v in r[1:5])
            rate1 = scale * c_sum / c_n if c_n else None
            rate0 = scale * b_sum / b_n if b_n else None
            share1, share0 = (c_n / n1 if n1 else 0.0), (b_n / n0 if n0 else 0.0)
            reference = rate0 if rate0 is not None else overall0
            rate_effect = share1 * (rate1 - reference) if rate1 is not None else 0.0
            mix_effect = (share1 - share0) * (reference - overall0)
            out.append({
                "segment": r[0], "current": rate1, "baseline": rate0,
                "change": (rate1 - rate0) if rate1 is not None and rate0 is not None else None,
                "change_pct": _pct(rate1, rate0) if rate1 is not None and rate0 else None,
                "contribution": rate_effect + mix_effect,
                "rate_effect": rate_effect, "mix_effect": mix_effect, "weight": share0, "weight_now": share1,
            })
        return out

    async def volume_and_value(self, scope: Scope) -> dict[str, Any] | None:
        """Was it fewer records, or less in each one?"""
        m = scope.measure
        if m.kind != "sum" or not m.column:
            return None
        count = f"COUNT({quote(m.column)})"
        ev = await self.query(
            "Number of records and average per record",
            "SELECT\n  "
            + ",\n  ".join([
                f"{self._windowed(count, scope, scope.current)} AS current_records",
                f"{self._windowed(count, scope, scope.baseline)} AS baseline_records",
                f"{self._windowed(f'AVG({quote(m.column)})', scope, scope.current)} AS current_average",
                f"{self._windowed(f'AVG({quote(m.column)})', scope, scope.baseline)} AS baseline_average",
            ])
            + f"\nFROM data\nWHERE {self._either(scope)}{self.filters_sql(scope.filters)}",
        )
        n1, n0, a1, a0 = (_num(v) for v in ev.rows[0])
        if not n1 or not n0:
            return None
        return {
            "current_records": n1, "baseline_records": n0,
            "current_average": a1, "baseline_average": a0,
            "volume_effect": (n1 - n0) * a0, "value_effect": (a1 - a0) * n1, "evidence": ev.id,
        }

    async def decompose(
        self, scope: Scope, total_change: float, *, limit: int = MAX_DIMENSIONS, named: dict[str, str] | None = None
    ) -> list[dict[str, Any]]:
        if scope.measure.denominator and not scope.measure.adds_up:
            return []  # the shares would not add up to the change, so there is no honest split
        skip = {f[0] for f in scope.filters}
        found = []
        for dim in [d for d in self.profile.dimensions if d not in skip][:limit]:
            where = f" within {scope.filters[-1][1]}" if scope.filters else ""
            split = await self.split(
                scope, dim, total_change, f"{scope.measure.label} by {humanise(dim).lower()}{where}", (named or {}).get(dim),
            )
            if split:
                found.append(split)
        found.sort(key=lambda s: -s["score"])
        return found

    # ── Checks that could overturn the finding ────────────────────────

    async def challenge(
        self,
        scope: Scope,
        headline: dict[str, Any],
        series: list[dict[str, Any]],
        drivers: list[dict[str, Any]],
        drill: list[dict[str, Any]],
        path: list[dict[str, Any]],
        partial_left_out: bool,
        history: str,
        place: dict[str, Any] | None = None,
    ) -> tuple[list[dict[str, Any]], dict[str, Any] | None]:
        """`history` is the id of the query that `series` came from."""
        checks: list[dict[str, Any]] = []

        def add(
            key: str, title: str, status: str, detail: str, evidence: str | None = None, *, can_lower: bool | None = None
        ) -> None:
            """`can_lower`: had it come out badly, the grade would be lower. True of any check that passes or warns."""
            checks.append({
                "id": key, "title": title, "status": status, "detail": detail, "evidence": evidence,
                "can_lower": status in ("pass", "warn") if can_lower is None else can_lower,
            })

        t, g = quote(scope.time_column), scope.grain
        fmt = lambda v, signed=False: self.profile.fmt(v, scope.measure, signed=signed)  # noqa: E731

        # 1. Normal wobble
        values = [(s["period"], s["value"]) for s in series if s["value"] is not None]
        before = [self.even(scope, p, float(v)) for p, v in values if p < scope.current.start.isoformat()]
        reading = anomaly.read([*before, _num(headline["current"])])
        normal = "Is this just normal movement?"
        if not reading:
            add("variation", normal, "unknown",
                f"Not enough history to say. Only {len(before)} earlier {g}{'s' if len(before) != 1 else ''} to compare.",
                history)
        else:
            alike = f", each counted as {(scope.current.end - scope.current.start).days} days," if g == "month" and scope.measure.kind == "sum" else ""
            seen = f"Earlier {g}s{alike} point to about {fmt(reading.expected)}, and it came in at {fmt(headline['current'])}."
            if reading.unusual():
                add("variation", normal, "pass", f"Unlikely. {seen} That is well outside the usual spread.", history)
            elif reading.distance < 1.5:
                add("variation", normal, "warn", f"Quite possibly. {seen} That is within the usual spread.", history)
            else:
                add("variation", normal, "warn", f"Hard to rule out. {seen} That is at the edge of the usual spread.", history)

        # The same question for the segment that was found
        seg = place
        if seg:
            # An ordinary total is no longer a doubt, so the grade hangs on this check in its place.
            decides = checks[0]["status"] == "warn"
            if decides:
                checks[0].update(status="note", can_lower=False)
                checks[0]["detail"] += " The next check looks at the segment on its own."
            add("segment", f"Is {seg['segment']} outside its own normal range?", "pass",
                f"Yes. Its earlier {g}s point to about {fmt(seg['expected'])}, and it came in at "
                f"{fmt(seg['current'])}.", seg["evidence"], can_lower=decides)

        # 2. Unfinished period
        calendar = None
        if self._calendar_from in self.evidence:
            # It ran first, but this is where the write-up needs it, so this is where it is numbered.
            self.evidence.remove(self._calendar_from)
            self.evidence.append(self._calendar_from)
            calendar = self._calendar_from.id
        if scope.unfinished:
            last = self._calendar[1] if self._calendar else scope.current.start
            add("complete", "Is the period finished?", "warn",
                f"No. The data stops on {last.day} {last:%b %Y}, so {scope.current.phrase} is only partly in. "
                "Totals will look low until it is.", calendar)
        else:
            # Left to itself the engine only takes a finished period, so then there was nothing to fail.
            add("complete", "Is the period finished?", "pass",
                f"Yes. The latest {g} is still filling up, so {scope.current.phrase} was used instead."
                if partial_left_out else f"Yes, {scope.current.phrase} is complete.",
                calendar, can_lower=scope.chosen)

        # 3. Missing days
        days = f"COUNT(DISTINCT CAST({t} AS DATE))"
        if g != "day":
            ev = await self.query(
                "Days with data in each period",
                f"SELECT {self._windowed(days, scope, scope.current)} AS current_days,\n"
                f"  {self._windowed(days, scope, scope.baseline)} AS baseline_days\n"
                f"FROM data\nWHERE {self._either(scope)}",
            )
            d1, d0 = int(ev.rows[0][0]), int(ev.rows[0][1])
            length1 = (scope.current.end - scope.current.start).days
            length0 = (scope.baseline.end - scope.baseline.start).days
            coverage1, coverage0 = d1 / length1, d0 / length0
            if min(coverage1, coverage0) < 0.8 * max(coverage1, coverage0):
                add("coverage", "Is any data missing?", "warn",
                    f"Possibly. In {scope.current.phrase} there are records on {d1} days; "
                    f"in {scope.baseline.phrase}, {d0}.", ev.id)
            else:
                add("coverage", "Is any data missing?", "pass",
                    f"No sign of it. Records on {d1} days, against {d0} before.", ev.id)
            if scope.measure.kind == "sum" and length1 != length0 and headline["change_pct"] is not None:
                per_day = _pct(headline["current"] / length1, headline["baseline"] / length0)
                if per_day is not None and (per_day * headline["change_pct"] <= 0
                                            or abs(per_day) < 0.5 * abs(headline["change_pct"])):
                    headline["per_day_pct"] = per_day
                    add("length", "Are the periods the same length?", "warn",
                        f"No, {length1} days against {length0}. Per day the change is {per_day:+.1f}%.",
                        headline["evidence"])

            if seg and path:
                await self._part_arrived(scope, path, add)
                self._renamed(drivers if len(path) == 1 else drill, path[-1], add)

        # 4. One record doing all the work
        if scope.measure.kind == "sum" and scope.measure.column:
            col = quote(scope.measure.column)
            # Of the place that is named, when the finding is about one.
            one = replace(scope, filters=[*scope.filters, *[(p["dimension"], p["segment"]) for p in path]]) if seg else scope
            inside = f" for {seg['segment']}" if seg else ""
            ev = await self.query(
                f"Largest single records in either period{inside}",
                f"SELECT CAST({t} AS DATE) AS day, {col} AS value,\n"
                f"  CASE WHEN {self._within(scope, scope.current)} THEN 'current' ELSE 'baseline' END AS period\n"
                f"FROM data\nWHERE {self._either(scope)}{self.filters_sql(one.filters)} AND {col} IS NOT NULL\n"
                f"ORDER BY ABS({col}) DESC\nLIMIT 5",
            )
            change = seg["current"] - seg["baseline"] if seg else headline["change"]
            if ev.rows and change:
                day, value, side = ev.rows[0]
                effect = _num(value) if side == "current" else -_num(value)
                without = change - effect
                if without * change <= 0 or abs(without) < 0.5 * abs(change):
                    add("single", "Is one record responsible?", "warn",
                        f"Largely. One record of {fmt(_num(value))} on {period_label(_to_date(day), "day")} makes the difference: "
                        f"without it the change{inside} is {fmt(without, True)}.", ev.id)
                else:
                    add("single", "Is one record responsible?", "pass",
                        f"No. Without the largest record ({fmt(_num(value))}) the change{inside} is still {fmt(without, True)}.",
                        ev.id)

        # 5. More blanks than before
        watch = [c for c in [scope.measure.column, drivers[0]["dimension"] if drivers else None] if c]
        if watch:
            ev = await self.query(
                "Blank values in each period",
                "SELECT\n  " + ",\n  ".join(
                    f"100 * COUNT(*) FILTER (WHERE {self._within(scope, w)} AND {quote(c)} IS NULL) "
                    f"/ NULLIF({self._windowed('COUNT(*)', scope, w)}, 0) AS {quote(f'{c}_{name}_blank_pct')}"
                    for c in watch for name, w in (("current", scope.current), ("baseline", scope.baseline))
                ) + f"\nFROM data\nWHERE {self._either(scope)}",
            )
            row = [_num(v) for v in ev.rows[0]]
            worse = [(c, row[i * 2], row[i * 2 + 1]) for i, c in enumerate(watch) if row[i * 2] - row[i * 2 + 1] > 5]
            if worse:
                c, now, then = worse[0]
                add("blanks", "Did recording get worse?", "warn",
                    f"Yes. {humanise(c)} is blank in {now:.0f}% of records, up from {then:.0f}%.", ev.id)
            else:
                add("blanks", "Did recording get worse?", "pass", "No increase in blank values.", ev.id)

        # 6. The same finding under other reasonable choices
        focus, subject = scope, None
        if seg and reading and not reading.unusual():
            # The finding is about the segment. The total barely moved, so its direction means little.
            focus = replace(scope, filters=[*scope.filters, *[(p["dimension"], p["segment"]) for p in path]])
            subject = seg["segment"]
        ways = await alternatives.explore(self, focus, subject) if headline["change"] and not scope.unfinished else None
        if ways:
            add(*alternatives.as_check(ways, g))

        # 7. Same thing last year
        if scope.compare_to == "previous" and headline["change"]:
            status, detail, evidence = await self.last_year(scope, headline["change_pct"])
            if status == "note" and g != "day" and not path and reading and reading.unusual():
                # One product in one region is not a season. Everything at once may well be.
                status, detail = "warn", f"{detail} A change across everything can be a holiday or a season."
            add("season", f"Does this happen every {scope.current.start:%B}?", status, detail, evidence)
            if g == "day" and headline["change_pct"] is not None:
                await self._same_weekday(scope, headline["change_pct"], add)

        # 8. What the figures cannot show
        mixed = self.profile.mixed_currency(scope.measure)
        if mixed:
            add("currency", "Is everything in one currency?", "warn",
                f"No. The amounts are in {mixed} and were added up as plain numbers, so this total means little. "
                "Look at one currency at a time.")
        if scope.measure.kind == "ratio" and scope.measure.column and scope.measure.denominator.startswith("COUNT("):  # type: ignore[union-attr]
            add("weights", "Does each record count the same?", "note",
                "Yes. This is a plain average of the records, so a small one counts as much as a large one.")
        if self.profile.skipped:
            add("skipped", "Was every column compared?", "note",
                "No. " + ", ".join(f"{humanise(c)} has {n:,} different values" for c, n in self.profile.skipped[:3])
                + ", more than can be compared here.")
        return checks, ways

    async def _part_arrived(self, scope: Scope, path: list[dict[str, Any]], add: Callable[..., None]) -> None:
        """A file where one region's last days are missing has records on every day, from the others."""
        focus = replace(scope, filters=[*scope.filters, *[(p["dimension"], p["segment"]) for p in path]])
        name, days = " / ".join(str(p["segment"]) for p in path), f"COUNT(DISTINCT CAST({quote(scope.time_column)} AS DATE))"
        ev = await self.query(
            f"Days with data and totals for {name}",
            "SELECT " + ",\n  ".join(
                f"{self._windowed(what, focus, w)} AS {label}_{part}"
                for what, part in ((days, "days"), (scope.measure.numerator, "total"))
                for w, label in ((scope.current, "current"), (scope.baseline, "baseline"))
            ) + f"\nFROM data\nWHERE {self._either(focus)}{self.filters_sql(focus.filters)}",
        )
        d1, d0, now, then = (_num(v) for v in ev.rows[0])
        # Fewer days but as much on each of them: days are missing. A real fall thins out every day.
        if d0 >= 3 and 0 < d1 <= 0.75 * d0 and now / d1 >= 0.7 * (then / d0):
            add("arrived", f"Is {name} in for the whole {scope.grain}?", "warn",
                f"Perhaps not. It has records on {d1:.0f} days against {d0:.0f} before, and as much as usual on each of them.",
                ev.id)

    @staticmethod
    def _renamed(splits: list[dict[str, Any]], last: dict[str, Any], add: Callable[..., None]) -> None:
        """West stops and Western begins: nothing was lost but a name."""
        split = next((s for s in splits if s["dimension"] == last["dimension"]), None)
        gone = next((s for s in split["segments"] if s["segment"] == last["segment"]), None) if split else None
        if not split or not gone:
            return
        old, new = (gone, None) if not gone["current"] else (None, gone) if not gone["baseline"] else (None, None)
        for s in split["segments"]:
            if old and not s["baseline"] and 0.5 <= s["current"] / old["baseline"] <= 2:
                new = s
            elif new and not old and not s["current"] and s["baseline"] and 0.5 <= new["current"] / s["baseline"] <= 2:
                old = s
        if old and new:
            add("renamed", "Was something only renamed?", "warn",
                f"Perhaps. {old['segment']} stops and {new['segment']} starts in the same period, at about the same size.",
                split["evidence"])

    async def _same_weekday(self, scope: Scope, now_pct: float, add: Callable[..., None]) -> None:
        """A shop that closes on Sundays falls every Sunday."""
        def earlier(w: Window) -> Window:
            return Window(shift(w.start, "day", -7), shift(w.end, "day", -7), period_label(shift(w.start, "day", -7), "day"))

        title = f"Does this happen every {scope.current.start:%A}?"
        try:
            then = await self.headline(replace(scope, current=earlier(scope.current), baseline=earlier(scope.baseline)))
        except CannotInvestigate:
            return
        if then["change_pct"] is None:
            return
        step = f"{then['change_pct']:+.1f}%"
        if now_pct and then["change_pct"] / now_pct >= 0.5:
            add("weekday", title, "warn", f"It may. The same step a week earlier was {step}.", then["evidence"])
        else:
            add("weekday", title, "pass", f"Not last week: the same step was {step}.", then["evidence"])

    async def last_year(self, scope: Scope, now_pct: float | None) -> tuple[str, str, str | None]:
        """Was there the same step a year earlier? Status, what to say, and the query. A note when nobody can tell."""
        first, last, _ = self.calendar_seen
        g, back = scope.grain, {"day": 364, "week": 52, "month": 12}[scope.grain]

        def earlier(w: Window) -> Window:
            start = shift(w.start, g, -back)
            return Window(start, shift(start, g, 1), period_label(start, g))

        current, baseline = earlier(scope.current), earlier(scope.baseline)
        if baseline.start < first:  # before the first day, or in a period that began before it
            size, newest = whole_periods(first, last, g), shift(scope.current.start, g, 2) > last
            reason = (
                f"The data covers {size} {g}{'s' if size != 1 else ''}." if newest and size < back
                else f"The data only starts on {first.day} {first:%b %Y}."
            )
            return "note", f"Cannot say. {reason}", self._calendar_from.id if self._calendar_from else None
        try:
            then = await self.headline(replace(scope, current=current, baseline=baseline))
        except CannotInvestigate:
            return "note", "Cannot say. There are no records for the same step a year earlier.", self.evidence[-1].id
        if now_pct is None:
            return "note", f"Cannot say. There was nothing in {scope.baseline.phrase}, so the size of the step is unknown.", then["evidence"]
        if then["change_pct"] is None:
            return "note", f"Cannot say. There was nothing in {baseline.phrase} to compare with.", then["evidence"]
        step = f"{then['change_pct']:+.1f}%"
        if then["change_pct"] / now_pct >= 0.5:
            return "warn", f"It may be seasonal. The same step a year earlier was {step}.", then["evidence"]
        return "pass", f"It did not last year: the same step was {step}.", then["evidence"]

    async def _unusual_place(self, scope: Scope, series: list[dict[str, Any]]) -> tuple[places.Place | None, dict[str, Any] | None]:
        """The place furthest from its own history, and what was compared. Nothing when there is too little of it."""
        m, dims = scope.measure, [d for d in self.profile.dimensions if d not in {f[0] for f in scope.filters}]
        if not dims or m.kind != "sum" or not m.adds_up or scope.compare_to != "previous":
            return None, None
        first = self.calendar_seen[0]
        oldest = period_start(first, scope.grain)
        if oldest < first:
            oldest = shift(oldest, scope.grain, 1)  # the first one is only partly in
        start = max(oldest, shift(scope.current.start, scope.grain, -anomaly.WINDOW))
        totals = {p["period"]: self.even(scope, p["period"], float(p["value"])) for p in series}
        history, day = [], start
        while day < scope.current.start:
            history.append(totals.get(day.isoformat(), 0.0))
            day = shift(day, scope.grain, 1)
        periods = len(history)
        if periods < anomaly.MIN_HISTORY:
            return None, None
        dims = dims[:MAX_DIMENSIONS]
        ev = await self.query(
            f"Every place against its own earlier {scope.grain}s, the furthest first",
            places.sql(m.numerator, scope.time_column, scope.grain, dims, start, scope.current.start,
                       scope.current.end, periods, self.filters_sql(scope.filters), anomaly.odd_ones(history)),
        )
        found, compared = places.read(ev.rows, dims)
        chosen, other = places.choose(found, compared, periods)
        one = await self._one_record(scope, chosen) if chosen and chosen.where and m.column else None
        if one:
            chosen = other = None
        return chosen, {
            "one_record": one,
            "compared": compared, "periods": periods, "evidence": ev.id, "stopped": places.stopped(found, chosen),
            "also": other and {"segment": other.name, "current": other.current, "baseline": other.previous,
                               "expected": other.expected},
        }

    async def _one_record(self, scope: Scope, place: places.Place) -> dict[str, Any] | None:
        """The record that makes this place look unusual all by itself. One huge order is no change in a region."""
        col, t = quote(scope.measure.column or ""), quote(scope.time_column)
        ev = await self.query(
            f"Largest single record for {place.name} in {scope.current.phrase}",
            f"SELECT CAST({t} AS DATE) AS day, {col} AS value\nFROM data\n"
            f"WHERE {self._within(scope, scope.current)}{self.filters_sql([*scope.filters, *place.where])} AND {col} IS NOT NULL\n"
            f"ORDER BY ABS({col}) DESC\nLIMIT 1",
        )
        value = _num(ev.rows[0][1]) if ev.rows else 0.0
        if value * place.off <= 0 or abs(value) < ONE_RECORD * abs(place.off):
            return None
        return {"segment": place.name, "value": value, "day": period_label(_to_date(ev.rows[0][0]), "day"), "evidence": ev.id}

    async def locate(self, scope: Scope, total: float, series: list[dict[str, Any]]) -> dict[str, Any]:
        """Where the change sits: `drivers`, `path`, `drill`, `place` and `searched`.

        With enough history the place is the one furthest from its own. Without it, all that can be
        said is which segment carries more of the change than its size would.
        """
        place, searched = await self._unusual_place(scope, series)
        named = dict(place.where) if place else {}
        drivers = await self.decompose(scope, total, named=named) if total or named else []
        path: list[dict[str, Any]] = []
        drill: list[dict[str, Any]] = []

        def step(split: dict[str, Any], segment: dict[str, Any]) -> None:
            path.append({
                "dimension": split["dimension"], "label": split["label"], "segment": segment["segment"],
                "contribution": segment["contribution"],
                "share": segment["contribution"] / total * 100 if total else None,
            })

        def segment_in(split: dict[str, Any]) -> dict[str, Any] | None:
            return next((s for s in split["segments"] if str(s["segment"]) == named.get(split["dimension"])), None)

        if searched and not named:
            return {"drivers": drivers, "path": [], "drill": [], "place": None, "searched": searched}
        if named and place:
            # The split that tells the most comes first, unless that segment as a whole went the other way.
            known = [(s, seg) for s in drivers if (seg := segment_in(s))]
            if not known:
                return {"drivers": drivers, "path": [], "drill": [], "place": None, "searched": searched}
            best, top = max(known, key=lambda k: k[1]["contribution"] * place.off > 0)
        else:
            if not drivers or drivers[0]["score"] < CONCENTRATED:
                return {"drivers": drivers, "path": [], "drill": [], "place": None, "searched": None}
            best, top = drivers[0], drivers[0]["segments"][0]
        drivers = [best, *[s for s in drivers if s is not best]]
        step(best, top)
        if not scope.measure.denominator and top["contribution"]:  # parts of an average do not chain through a filter
            await self._step("drill", f"Looking inside {best['label'].lower()} {top['segment']}")
            focus = replace(scope, filters=[*scope.filters, (best["dimension"], top["segment"])])
            second = next((d for d in named if d != best["dimension"]), None)
            if second:
                inner = await self.split(
                    focus, second, top["contribution"],
                    f"{scope.measure.label} by {humanise(second).lower()} within {top['segment']}", named[second],
                )
                inside = [inner] if inner else []
            else:
                inside = await self.decompose(focus, top["contribution"], limit=5)
            if inside:
                shown = inside[0]
                shown["within"] = [{"dimension": d, "segment": v} for d, v in focus.filters]
                for seg in shown["segments"]:
                    seg["share_of_total"] = seg["contribution"] / total * 100 if total else None
                drill.append(shown)
                found = segment_in(shown) if second else (
                    shown["segments"][0] if not named and shown["score"] >= CONCENTRATED else None
                )
                if found:
                    step(shown, found)
        about = None
        if place and searched:
            about = {
                "segment": " / ".join(str(p["segment"]) for p in path), "current": place.current,
                "baseline": place.previous, "change_pct": _pct(place.current, place.previous),
                "expected": place.expected, "distance": round(place.distance, 1), "evidence": searched["evidence"],
            }
        return {"drivers": drivers, "path": path, "drill": drill, "place": about, "searched": searched}

    # ── The whole thing ───────────────────────────────────────────────

    async def investigate(self, scope: Scope, partial_left_out: bool = False) -> dict[str, Any]:
        m = scope.measure
        await self._step("notice", f"Measuring {m.label.lower()} in {scope.current.phrase}")
        headline = await self.headline(scope)
        series = await self.series(scope)
        history = self.evidence[-1].id

        drivers: list[dict[str, Any]] = []
        path: list[dict[str, Any]] = []
        drill: list[dict[str, Any]] = []
        components = place = searched = None
        if headline["change"]:
            splits = min(len(self.profile.dimensions), MAX_DIMENSIONS)
            await self._step("decompose", f"Splitting the change {splits} different way{'s' if splits != 1 else ''}")
            found = await self.locate(scope, headline["change"], series)
            drivers, path, drill, place, searched = (found[k] for k in ("drivers", "path", "drill", "place", "searched"))
            components = await self.volume_and_value(scope)

        await self._step("challenge", "Trying to prove the finding wrong")
        checks, ways = await self.challenge(scope, headline, series, drivers, drill, path, partial_left_out, history, place)
        # Without enough history nobody can say whether this is ordinary, and that is a doubt too.
        warned = [c["id"] for c in checks if c["status"] == "warn"]
        unsure = any(c["id"] == "variation" and c["status"] == "unknown" for c in checks)
        verdict = (
            "flat" if not headline["change"]
            else "noise" if "variation" in warned
            else "caution" if warned or unsure
            else "solid"
        )
        findings = {
            "headline": headline, "series": series,
            "drivers": drivers, "path": path, "drill": drill,
            "components": components, "checks": checks, "alternatives": ways, "place": place, "searched": searched,
        }
        # What the write-up rests on comes first and is numbered without gaps. What was run and
        # led nowhere follows, so it is there to see and a reader never wonders where E8 went.
        cited = _cited(findings)
        for e in self.evidence:
            e.used = e.id in cited
        self.evidence.sort(key=lambda e: not e.used)
        new_ids = {e.id: f"E{i}" for i, e in enumerate(self.evidence, 1)}
        for e in self.evidence:
            e.id = new_ids[e.id]
        findings = _renumber(findings, new_ids)
        return {
            "scope": {
                "metric": m.key, "metric_label": m.label, "format": m.format,
                "currency": self.profile.currency, "kind": m.kind,
                "time_column": scope.time_column, "grain": scope.grain,
                "current": scope.current.as_dict(), "baseline": scope.baseline.as_dict(),
                "compare_to": scope.compare_to, "adds_up": m.adds_up,
            },
            **findings, "verdict": verdict, "checks_that_can_lower": checks_that_can_lower(checks),
            "evidence": [e.as_dict() for e in self.evidence],
        }
