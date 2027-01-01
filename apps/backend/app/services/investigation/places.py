"""Where did it happen? Every place against its own history.

A place is the whole table, one segment (West), or two together (Trail Pack in West). Ranking
segments by how much they moved finds the biggest or the noisiest one, and misses a small one that
collapsed. So each place is held against a straight line through its own earlier periods, in one
query that anyone can run again.

Many places are compared, and the more there are, the further one strays by luck. `limit` rises
with their number. `scripts/measure_accuracy.py` shows how often the answer is right.
"""
from __future__ import annotations

import itertools
from collections.abc import Sequence
from dataclasses import dataclass
from datetime import date
from statistics import NormalDist
from typing import Any

from app.services import anomaly
from app.services.profile import Grain, lit, quote

MAX_PAIRED = 6  # pairs are made of this many columns, those with the fewest values first
LUCK = 0.01  # how often the furthest of all places may pass the limit when nothing happened
WIDER = 2.0  # a wider place is named instead when it is off by this many times as much
HOLDS = 0.7  # of a total that moved, for one part to be named in its place
REST = 0.3  # and what is left may have moved this much as far
LEADS = 3.0  # of two places that moved in opposite directions, this many times as much comes first
CLOSE = 0.9  # a narrower place that holds it all is named when it is this nearly as far out
NEWS = 0.5  # this much of it has to be new, or last period's news is told again
_KEPT = 200


@dataclass(frozen=True)
class Place:
    where: tuple[tuple[str, str], ...]  # (column, value), none for the whole table
    current: float
    previous: float
    expected: float
    distance: float  # from expected, in units of its usual scatter

    @property
    def name(self) -> str:
        return " / ".join(v for _, v in self.where)

    @property
    def off(self) -> float:
        return self.current - self.expected

    def inside(self, other: Place) -> bool:
        return len(self.where) > len(other.where) and set(other.where) <= set(self.where)


def limit(places: int, periods: int) -> float:
    """How far the furthest of this many places has to be before it means something (Student's t)."""
    z = NormalDist().inv_cdf(1 - LUCK / max(places, 1) / 2)
    v = max(periods - 2, 1)
    return z + (z**3 + z) / (4 * v) + (5 * z**5 + 16 * z**3 + 3 * z) / (96 * v**2)


def sql(
    numerator: str, time_column: str, grain: Grain, dimensions: list[str], start: date, current: date, end: date,
    periods: int, filters: str = "", aside: Sequence[int] = (),
) -> str:
    """`start` is the first earlier period and `current` the one in question, which ends at `end`.

    `aside` are earlier periods that were odd for the whole table, counted from `start`. A holiday
    would make every place seem to wander, and nothing would stand out for half a year.
    """
    t = quote(time_column)
    # Months are of different length, so each counts as if it had the days of the current one.
    even = (
        f" * {(end - current).days} / MAX(day(last_day({t})))" if grain == "month" else ""
    )
    names = [quote(d) for d in dimensions]
    columns = "".join(f",\n    COALESCE(CAST({n} AS VARCHAR), '(blank)') AS {n}" for n in names)
    sets = ["(i)", *(f"(i, {n})" for n in names),
            *(f"(i, {a}, {b})" for a, b in itertools.combinations(names[:MAX_PAIRED], 2))]
    kept = [i for i in range(periods) if i not in aside]
    n, middle = len(kept), sum(kept) / len(kept)
    spread, ahead = sum((i - middle) ** 2 for i in kept), periods - middle
    usual = f"i < {periods}" + (f" AND i NOT IN ({', '.join(map(str, aside))})" if aside else "")
    grouped = ", ".join(names)
    return f"""WITH each_period AS (
  SELECT date_diff('{grain}', {lit(start)}, CAST(date_trunc('{grain}', {t}) AS DATE)) AS i{columns},
    {numerator}{even} AS amount
  FROM data
  WHERE {t} >= {lit(start)} AND {t} < {lit(end)}{filters}
  GROUP BY ALL
), place AS (
  SELECT i, {grouped}, SUM(amount) AS v
  FROM each_period
  GROUP BY GROUPING SETS ({', '.join(sets)})
), line AS (
  SELECT {grouped},
    COALESCE(SUM(v) FILTER (i = {periods}), 0) AS current,
    COALESCE(SUM(v) FILTER (i = {periods - 1}), 0) AS previous,
    COALESCE(SUM(v) FILTER ({usual}), 0) / {n} AS average,
    COALESCE(SUM(v * (i - {middle:g})) FILTER ({usual}), 0) / {spread:g} AS slope,
    COALESCE(SUM(v * v) FILTER ({usual}), 0) AS squares
  FROM place
  GROUP BY ALL
), reading AS (
  SELECT *, average + slope * {ahead:g} AS expected,
    GREATEST(
      SQRT(GREATEST(squares - {n} * average * average - slope * slope * {spread:g}, 0) / {n - 2}
        * {1 + 1 / n + ahead**2 / spread:.6f}),
      0.02 * ABS(average), 1e-9) AS usual_scatter
  FROM line
)
SELECT {grouped}, current, previous, expected, usual_scatter,
  ABS(current - expected) / usual_scatter AS distance, COUNT(*) OVER () AS places_compared
FROM reading
QUALIFY distance >= 2 OR COALESCE({grouped}) IS NULL
ORDER BY COALESCE({grouped}) IS NULL DESC, distance DESC
LIMIT {_KEPT}"""


def read(rows: list[list[Any]], dimensions: list[str]) -> tuple[list[Place], int]:
    """The places in the answer of `sql`, and how many were compared."""
    n = len(dimensions)
    found = [
        Place(tuple((d, str(v)) for d, v in zip(dimensions, r, strict=False) if v is not None),
              float(r[n]), float(r[n + 1]), float(r[n + 2]), float(r[n + 4]))
        for r in rows
    ]
    return found, int(rows[0][n + 5]) if rows else 0


def stopped(found: list[Place], chosen: Place | None) -> dict[str, dict[str, Any]]:
    """Segments with nothing at all where there always was something, by column. The one named is left out."""
    gone: dict[str, list[Place]] = {}
    for p in found:
        if len(p.where) == 1 and not p.current and p.previous > 0 and p.expected > 0 and not (chosen and p.where[0] in chosen.where):
            gone.setdefault(p.where[0][0], []).append(p)
    return {
        column: {"segments": [p.name for p in sorted(places, key=lambda p: -p.previous)],
                 "previous": sum(p.previous for p in places)}
        for column, places in gone.items()
    }


def _unusual(found: list[Place], compared: int, periods: int) -> list[Place]:
    far = limit(compared, periods)
    return [
        p for p in found
        # The total is one place that was always going to be looked at, so its bar is lower.
        if p.distance >= (far if p.where else anomaly.TOTAL_LIMIT)
        and (p.current - p.previous) * p.off > 0 and abs(p.current - p.previous) >= NEWS * abs(p.off)
    ]


def choose(found: list[Place], compared: int, periods: int) -> tuple[Place | None, Place | None]:
    """The place to name, and another one that has a story of its own. None when none is unusual.

    It starts at the most unusual place and goes to a wider one while that is off by far more. A
    whole region that fell is then not told as one product in it, and one product in one region is
    not told as the region.
    """
    unusual = _unusual(found, compared, periods)

    def widest(at: Place) -> Place:
        while wider := [p for p in unusual if at.inside(p) and p.off * at.off > 0 and abs(p.off) >= WIDER * abs(at.off)]:
            at = max(wider, key=lambda p: p.distance)
        # Region and product can be as far out as each other. The narrower one says more.
        inside = [p for p in unusual if at.where and p.inside(at) and p.distance >= CLOSE * at.distance and _is_all_of(p, at)]
        return max(inside, key=lambda p: p.distance, default=at)

    at = max(unusual, key=lambda p: p.distance, default=None)
    if at is None:
        return None, None
    at = widest(at)
    if not at.where:
        # Everything moved, or one part did and took the total along. Something did happen, so the
        # bar for saying where is that of a single place.
        parts = [p for p in found if len(p.where) == 1 and p.distance >= anomaly.TOTAL_LIMIT and _is_all_of(p, at)]
        return max(parts, key=lambda p: p.distance, default=at), None
    # A station that took in the passengers of a closed line is the strangest. The line is the news.
    apart = [p for p in unusual if p.where and p.off * at.off < 0]
    if not apart:
        return at, None
    other = widest(max(apart, key=lambda p: p.distance))
    return (other, at) if abs(other.off) >= LEADS * abs(at.off) else (at, other)


def _is_all_of(part: Place, total: Place) -> bool:
    """The part holds most of it, and what is left around it hardly moved."""
    if part.off * total.off <= 0 or abs(part.off) < HOLDS * abs(total.off):
        return False
    rest, usual = total.off - part.off, total.expected - part.expected
    if usual <= 0 or part.expected <= 0:
        return True
    return rest * part.off <= 0 or abs(rest / usual) < REST * abs(part.off / part.expected)
