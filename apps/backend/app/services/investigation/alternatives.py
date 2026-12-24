"""Would another analyst, making other reasonable choices, say the same?

The headline rests on choices nobody sees: what to compare with, whether to keep the few
largest records, whether to look at a total or a daily average. Each one is defensible, so
the finding is worked out again under every combination. A result that needs one particular
choice to hold is marked as doubtful. This is a small "multiverse analysis".

Only a different calculation, or the same one on different records, counts as another way.
A daily average of weeks that all have seven days is the total again, so it is left out. What
decides is the arithmetic and the records behind it, never whether two answers look alike.
"""
from __future__ import annotations

import math
import statistics
from dataclasses import dataclass
from typing import TYPE_CHECKING, Any

from app.services.profile import lit, quote, shift

if TYPE_CHECKING:
    from app.services.investigation.engine import Investigator, Scope

HOLDS = 0.8  # share of the ways that must point in the same direction
LARGEST = 0.01  # share of the records left out for being the largest

RECORDS = {
    "all": "Every record",
    "without_largest": "Without the largest 1% of records",
    "without_top_day": "Without the busiest day of each period",
}
BASES = {"total": "Total", "per_day": "Per day with data"}
LOOKS_BACK = {"previous": 1, "mean_4": 4, "median_8": 8}  # earlier periods each comparison uses
MAIN = ("previous", "all", "total")  # how the headline itself is worked out


@dataclass(frozen=True)
class _Period:
    value: float
    days: int  # with data
    records: int

    @property
    def per_day(self) -> float:
        return self.value / self.days if self.days else 0.0


def _same_records(a: list[_Period], b: list[_Period]) -> bool:
    """Were these worked out from the same records?

    Each is what one whole left after some records were taken out. They are the same when as
    many are left in every period, on as many days, with the same sum. The sum is there to tell
    apart two days that hold as many records.
    """
    return all(
        (x.records, x.days) == (y.records, y.days) and math.isclose(x.value, y.value, rel_tol=1e-9)
        for x, y in zip(a, b, strict=True)
    )


def _baselines(grain: str, compare_to: str) -> dict[str, str]:
    if compare_to == "year_ago":
        return {"previous": "The same period a year earlier"}
    return {
        "previous": f"The {grain} before",
        "mean_4": f"Average of the 4 {grain}s before",
        "median_8": f"Middle of the 8 {grain}s before",
    }


def _sql(scope: Scope, records: str, filters: str) -> str:
    m, t = scope.measure, quote(scope.time_column)
    if scope.compare_to == "previous":
        inside = f"{t} >= {lit(shift(scope.current.start, scope.grain, -8))} AND {t} < {lit(scope.current.end)}"
    else:
        inside = " OR ".join(
            f"({t} >= {lit(w.start)} AND {t} < {lit(w.end)})" for w in (scope.baseline, scope.current)
        )
    when = f"CAST(date_trunc('{scope.grain}', {t}) AS DATE) AS period, CAST({t} AS DATE) AS day"
    source = f"  FROM data\n  WHERE ({inside}){filters}\n"
    if records == "without_largest":
        # Left out by rank. Many records can share the size at the cut, so each period gives up
        # its fair share of those: "turn" runs from 0 to 1 through the equal ones of a period.
        days = (
            f"WITH records AS (\n  SELECT {when}, {quote(m.column or '')} AS value\n{source}"
            "), turns AS (\n  SELECT *, ROW_NUMBER() OVER (PARTITION BY period, value ORDER BY day)\n"
            "    / COUNT(*) OVER (PARTITION BY period, value) AS turn\n  FROM records\n"
            "), kept AS (\n  SELECT * FROM turns\n"
            "  QUALIFY ROW_NUMBER() OVER (ORDER BY ABS(value) DESC NULLS LAST, turn, period, value)\n"
            f"    > CEIL({LARGEST} * COUNT(value) OVER ())\n"
            "), days AS (\n  SELECT period, day, SUM(value) AS top, "
            f"{'COUNT(value)' if m.denominator else '1'} AS bottom, COUNT(*) AS records\n  FROM kept\n  GROUP BY 1, 2\n)"
        )
    else:
        days = (
            f"WITH days AS (\n  SELECT {when},\n"
            f"    {m.numerator} AS top, {m.denominator or '1'} AS bottom, COUNT(*) AS records\n{source}  GROUP BY 1, 2\n)"
        )
    skip = 1 if records == "without_top_day" else 0
    value = m.ratio("SUM(top)", "SUM(bottom)") if m.denominator else "SUM(top)"
    return (
        f"{days}, ranked AS (\n"
        "  SELECT *, ROW_NUMBER() OVER (PARTITION BY period ORDER BY top DESC NULLS LAST, day) AS place FROM days\n)\n"
        f"SELECT period, {value} AS value, COUNT(*) AS days, CAST(SUM(records) AS BIGINT) AS records\n"
        f"FROM ranked\nWHERE place > {skip}\nGROUP BY 1\nORDER BY 1"
    )


async def explore(inv: Investigator, scope: Scope, subject: str | None = None) -> dict[str, Any] | None:
    """Work the change out every other reasonable way. None when there are not two of them.

    `subject` names the segment when the finding is about one and not about the total.
    """
    m, grain = scope.measure, scope.grain
    if not m.adds_up:
        return None  # one customer can appear on two days, so days cannot be added together
    choices = ["all"]
    if m.column:
        choices.append("without_largest")
    if grain != "day":
        choices.append("without_top_day")
    bases = ["total"] if m.denominator or grain == "day" else ["total", "per_day"]
    names = _baselines(grain, scope.compare_to)
    first, _, _ = inv.calendar_seen
    if scope.compare_to == "previous":
        starts = [shift(scope.current.start, grain, -n) for n in range(9)]
    else:
        starts = [scope.current.start, scope.baseline.start]

    read: dict[str, tuple[str, list[_Period | None]]] = {}
    for kept in choices:
        ev = await inv.query(
            f"{m.label}{f' for {subject}' if subject else ''} by {grain}: {RECORDS[kept].lower()}",
            _sql(scope, kept, inv.filters_sql(scope.filters)),
        )
        found = {str(r[0])[:10]: r for r in ev.rows}

        def period(start: Any, found: dict[str, list[Any]] = found) -> _Period | None:
            row = found.get(start.isoformat())
            if row is None or row[1] is None:
                # Nothing sold is a real zero for a total, and no value for an average.
                return None if m.denominator or start < first else _Period(0.0, 0, 0)
            return _Period(float(row[1]), int(row[2]), int(row[3]))

        read[kept] = (ev.id, [period(s) for s in starts])

    ways: list[dict[str, Any]] = []
    main: dict[str, Any] | None = None
    for baseline in names:
        seen: list[list[_Period]] = []
        for kept, (evidence, periods) in read.items():
            used = [p for p in periods[:LOOKS_BACK[baseline] + 1] if p is not None]
            if len(used) <= LOOKS_BACK[baseline] or any(_same_records(used, s) for s in seen):
                continue
            seen.append(used)
            for basis in bases:
                if basis == "per_day" and len({p.days for p in used if p.days}) < 2:
                    continue  # every period divided by the same number is the total again
                current, *earlier = [p.per_day if basis == "per_day" else p.value for p in used]
                then = statistics.median(earlier) if baseline == "median_8" else statistics.fmean(earlier)
                if not then:
                    continue
                way = {
                    "baseline": baseline, "records": kept, "basis": basis, "current": current, "compared_with": then,
                    "change_pct": (current - then) / abs(then) * 100, "evidence": evidence,
                }
                if (baseline, kept, basis) == MAIN:
                    main = way
                else:
                    ways.append(way)
    if len(ways) < 2:
        return None

    # The direction of the finding itself, which can be a rise from zero.
    now, before = read["all"][1][:2]
    step = now.value - before.value if now and before else 0.0
    up = (step or (main or ways[0])["change_pct"]) > 0
    for w in [*ways, *([main] if main else [])]:
        w["agrees"] = w["change_pct"] != 0 and (w["change_pct"] > 0) == up
    agree = sum(w["agrees"] for w in ways)

    def shown(kind: str, labels: dict[str, str]) -> dict[str, str]:
        some = {w[kind] for w in [*ways, *([main] if main else [])]}
        return {k: v for k, v in labels.items() if k in some}

    return {
        "subject": subject, "direction": "up" if up else "down",
        "main": main, "ways": sorted(ways, key=lambda w: w["change_pct"]),
        "agree": agree, "total": len(ways), "holds": agree >= HOLDS * len(ways),
        "low_pct": min(w["change_pct"] for w in ways), "high_pct": max(w["change_pct"] for w in ways),
        "choices": {"baseline": shown("baseline", names), "records": shown("records", RECORDS), "basis": shown("basis", BASES)},
    }


def as_check(found: dict[str, Any], grain: str) -> tuple[str, str, str, str, str]:
    """The id of the check, its question, how it came out, the answer and the query."""
    agree, total = found["agree"], found["total"]
    start = f"Worked out {total} other ways, {found['subject'] or 'it'} {'rose' if found['direction'] == 'up' else 'fell'}"
    span = f"The answers run from {found['low_pct']:+.1f}% to {found['high_pct']:+.1f}%."
    if agree == total:
        low, high = (f"{size:.1f}%" for size in sorted((abs(found["low_pct"]), abs(found["high_pct"]))))
        status, detail = "pass", f"Yes. {start} {low if low == high else f'between {low} and {high}'}."
    elif found["holds"]:
        status, detail = "pass", f"Mostly. {start} in {agree} of them. {span}"
    else:
        status, detail = "warn", f"Not necessarily. {start} in {agree or 'none'} of them. {span}"
        shares = {}
        for kind, options in found["choices"].items():
            for key in options:
                some = [w["agrees"] for w in found["ways"] if w[kind] == key]
                if some and len(options) > 1:
                    shares[kind, key] = sum(some) / len(some)
        weakest = min(shares, key=lambda c: shares[c], default=None)
        if weakest and weakest[0] == "baseline" and weakest[1] != "previous":
            detail += f" It depends most on comparing with the {grain} before rather than a longer stretch."
        elif weakest and weakest[0] == "records":
            detail += " It depends most on a few large records or one busy day."
    return "choices", "Would another analyst agree?", status, detail, found["ways"][0]["evidence"]
