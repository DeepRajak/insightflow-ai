"""Is the latest value of a series out of line with its own history?

Fits a straight line through up to 26 earlier periods, sets aside the few that were
very unlike the others (a holiday, an outage), and measures how far the latest value lands from where the line points,
in units of the usual scatter.

The limits were chosen by running the whole engine on generated shops with nothing
in them. At these values about 3 in 100 are called unusual by mistake. Fast compound
growth (3% a week and up) raises that, because a line cannot follow it.
`tests/test_services/test_false_alarms.py` guards the figure.
"""
from __future__ import annotations

import itertools
import statistics
from dataclasses import dataclass

WINDOW = 26
MIN_HISTORY = 8
TOTAL_LIMIT = 2.75
ODD = 5.0  # an earlier period this far from the others, in units of usual scatter, is set aside


@dataclass
class Reading:
    expected: float
    distance: float  # from expected, in units of usual scatter
    step: float  # latest change
    typical_step: float  # median change before it
    scatter: float = 1.0  # one unit of distance

    def unusual(self, limit: float = TOTAL_LIMIT) -> bool:
        return self.distance >= limit and abs(self.step) >= 1.5 * self.typical_step


def _line(points: list[tuple[int, float]]) -> tuple[float, float, float, float]:
    """Where a straight line starts, how it slopes, the middle of its points and how far they spread."""
    n = len(points)
    middle, mean = sum(i for i, _ in points) / n, sum(v for _, v in points) / n
    spread = sum((i - middle) ** 2 for i, _ in points)
    slope = sum((i - middle) * (v - mean) for i, v in points) / spread
    return mean - slope * middle, slope, middle, spread


def odd_ones(history: list[float]) -> list[int]:
    """Which earlier periods say nothing about the usual ones, such as a holiday. A few at most."""
    start, slope, *_ = _line(list(enumerate(history)))
    gaps = [v - start - slope * i for i, v in enumerate(history)]
    centre = statistics.median(gaps)
    usual = max(1.4826 * statistics.median(abs(g - centre) for g in gaps), 1e-9)
    far = [i for i, g in enumerate(gaps) if abs(g - centre) > ODD * usual]
    return sorted(sorted(far, key=lambda i: -abs(gaps[i] - centre))[:max(1, len(history) // 6)])


def read(values: list[float]) -> Reading | None:
    """Compare the last value with the ones before it. None when there is too little history."""
    history, latest = list(values[-WINDOW - 1:-1]), values[-1] if values else 0.0
    n = len(history)
    if n < MIN_HISTORY:
        return None
    step = latest - history[-1]
    typical = statistics.median(abs(b - a) for a, b in itertools.pairwise(history))

    aside = odd_ones(history)
    kept = [(i, v) for i, v in enumerate(history) if i not in aside]
    start, slope, middle, spread = _line(kept)
    scatter = (sum((v - start - slope * i) ** 2 for i, v in kept) / (len(kept) - 2)) ** 0.5
    scatter *= (1 + 1 / len(kept) + (n - middle) ** 2 / spread) ** 0.5  # the line itself is uncertain
    scatter = max(scatter, 0.02 * abs(sum(v for _, v in kept) / len(kept)), 1e-9)
    expected = start + slope * n
    return Reading(expected, abs(latest - expected) / scatter, step, typical, scatter)
