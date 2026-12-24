"""How often do we call noise a finding? The product's promise depends on this staying low."""
from __future__ import annotations

import random

from app.services import anomaly
from app.services.insights_service import detect


def rate(make, runs: int = 3000) -> float:
    rng = random.Random(11)
    return sum(bool(anomaly.read(make(rng)).unusual()) for _ in range(runs)) / runs


def noisy(rng, spread, growth=0.0, last=1.0):
    values = [1000 * (1 + growth * i) * (1 + rng.gauss(0, spread)) for i in range(27)]
    values[-1] *= last
    return values


def test_false_alarms_on_plain_noise_stay_under_three_percent():
    for spread in (0.03, 0.1, 0.25):
        assert rate(lambda r, s=spread: noisy(r, s)) < 0.03


def test_steady_growth_is_not_an_alarm():
    assert rate(lambda r: noisy(r, 0.05, growth=0.02)) < 0.03


def test_real_drops_are_caught():
    assert rate(lambda r: noisy(r, 0.05, last=0.7)) > 0.95
    assert rate(lambda r: noisy(r, 0.05, growth=0.02, last=0.7)) > 0.95


def test_one_old_spike_does_not_hide_a_new_drop():
    def make(rng):
        values = noisy(rng, 0.05, last=0.7)
        values[10] *= 3
        return values

    assert rate(make) > 0.95


def test_watch_agrees_with_the_engine():
    rng = random.Random(5)
    found = [detect(noisy(rng, 0.08)) for _ in range(2000)]
    alarms = sum(bool(f) and f["kind"] == "anomaly" for f in found) / len(found)
    assert alarms < 0.03
