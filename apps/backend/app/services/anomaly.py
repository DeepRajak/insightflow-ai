"""Is the latest value of a series out of line with its own history?

Fits a straight line through up to 26 earlier periods, sets aside at most one old
spike, and measures how far the latest value lands from where the line points,
in units of the usual scatter.

The limits were chosen by running the whole engine on generated shops with nothing
in them. At these values about 3 in 100 are called unusual by mistake. Fast compound
growth (3% a week and up) raises that, because a line cannot follow it.
`tests/test_services/test_false_alarms.py` guards the figure.
"""
from __future__ import annotations

import statistics
from dataclasses import dataclass

WINDOW = 26
MIN_HISTORY = 8
TOTAL_LIMIT = 2.75
# A segment was picked for being the biggest mover, so it has to clear a higher bar.
SEGMENT_LIMIT = 3.25


@dataclass
class Reading:
    expected: float
    distance: float  # from expected, in units of usual scatter
    step: float  # latest change
    typical_step: float  # median change before it
    scatter: float = 1.0  # one unit of distance

    def unusual(self, limit: float = TOTAL_LIMIT) -> bool:
        return self.distance >= limit and abs(self.step) >= 1.5 * self.typical_step


def _line(values: list[float]) -> tuple[float, float]:
    n = len(values)
    middle, mean = (n - 1) / 2, sum(values) / n
    slope = sum((i - middle) * (v - mean) for i, v in enumerate(values)) / sum((i - middle) ** 2 for i in range(n))
    return mean - slope * middle, slope


def read(values: list[float]) -> Reading | None:
    """Compare the last value with the ones before it. None when there is too little history."""
    history, latest = list(values[-WINDOW - 1:-1]), values[-1] if values else 0.0
    n = len(history)
    if n < MIN_HISTORY:
        return None
    step = latest - history[-1]
    typical = statistics.median(abs(b - a) for a, b in zip(history, history[1:], strict=False))

    start, slope = _line(history)
    gaps = [v - start - slope * i for i, v in enumerate(history)]
    worst = max(range(n), key=lambda i: abs(gaps[i]))
    if abs(gaps[worst]) > 4 * max(statistics.stdev(gaps[:worst] + gaps[worst + 1:]), 1e-9):
        history[worst] = start + slope * worst
        start, slope = _line(history)
        gaps = [v - start - slope * i for i, v in enumerate(history)]

    scatter = (sum(g * g for g in gaps) / (n - 2)) ** 0.5
    scatter *= (1 + 1 / n + 3 * (n + 1) / (n * (n - 1))) ** 0.5  # the line itself is uncertain
    scatter = max(scatter, 0.02 * abs(sum(history) / n), 1e-9)
    expected = start + slope * n
    return Reading(expected, abs(latest - expected) / scatter, step, typical, scatter)
