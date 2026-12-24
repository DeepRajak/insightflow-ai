"""Goals: where a measure will land, how sure that is, and what it would take.

The forecast is deliberately simple. The rest of the period is filled in with the average
of the same weekday over the last four weeks. What makes it usable is that the same method
is replayed on earlier periods, at the same point in each, and its misses there become the
range shown now. With too few earlier periods there is no range, and it says so.
"""
from __future__ import annotations

import hashlib
import math
from dataclasses import replace
from datetime import UTC, date, datetime, timedelta
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.monitoring import Goal
from app.services import query_service
from app.services.insights_service import investigator_for, not_replaced, retire
from app.services.investigation.engine import CannotInvestigate
from app.services.profile import (
    Grain,
    Measure,
    Profile,
    build_profile,
    format_value,
    lit,
    period_label,
    period_start,
    quote,
    shift,
)

LOOKBACK = 28  # days the forecast learns from
MIN_REPLAYS = 4
MAX_REPLAYS = 12


class CannotTrack(ValueError):
    """This measure cannot have a goal. The message is shown as is."""


def trackable(profile: Profile) -> list[Measure]:
    """Only totals: an average or a distinct count does not build up day by day."""
    return [m for m in profile.measures if m.kind == "sum"]


# ── Arithmetic, no database ───────────────────────────────────────────


def _rest(days: list[float], cut: int, left: int, weekday: int) -> float:
    """Expected total of the `left` days after position `cut`, from the days before it."""
    recent = days[max(0, cut - LOOKBACK):cut]
    same: dict[int, list[float]] = {}
    for i, v in enumerate(recent):
        same.setdefault((weekday - len(recent) + i) % 7, []).append(v)
    overall = sum(recent) / len(recent) if recent else 0.0
    total = 0.0
    for n in range(left):
        seen = same.get((weekday + n) % 7)
        total += sum(seen) / len(seen) if seen else overall
    return total


def replay(days: list[float], first: date, start: date, elapsed: int, grain: Grain) -> list[dict[str, Any]]:
    """Make the same forecast at the same point of earlier periods, and see how far off it was."""
    out: list[dict[str, Any]] = []
    p = shift(start, grain, -1)
    while len(out) < MAX_REPLAYS:
        end = shift(p, grain, 1)
        length = (end - p).days
        done = min(elapsed, length - 1)
        at = (p - first).days
        if at + done < LOOKBACK or at < 0:
            break
        actual = sum(days[at:at + length])
        guess = sum(days[at:at + done]) + _rest(days, at + done, length - done, (p + timedelta(days=done)).weekday())
        if guess > 0:
            out.append({"period": p.isoformat(), "forecast": guess, "actual": actual, "off_pct": (actual - guess) / guess * 100})
        p = shift(p, grain, -1)
    return out


def best_run(days: list[float], length: int) -> tuple[float, int] | None:
    """The best total over `length` days in a row, and where it began."""
    if length < 1 or len(days) < length:
        return None
    window = best = sum(days[:length])
    where = 0
    for i in range(length, len(days)):
        window += days[i] - days[i - length]
        if window > best:
            best, where = window, i - length + 1
    return best, where


def judge(so_far: float, target: float, direction: str, days_left: int, forecast: float,
          low: float | None, high: float | None) -> str:
    up = direction == "at_least"
    if not days_left:
        return "met" if (so_far >= target) == up or so_far == target else "missed"
    if up and so_far >= target:
        return "met"
    if not up and so_far > target:
        return "missed"  # a limit cannot be un-spent
    if low is None or high is None:
        return "likely" if (forecast >= target) == up else "unlikely"
    if up:
        return "on_track" if low >= target else "behind" if high < target else "close"
    return "on_track" if high <= target else "behind" if low > target else "close"


# ── One goal ──────────────────────────────────────────────────────────


async def measure_progress(
    dataset: Dataset, profile: Profile, *, metric: str, grain: Grain, target: float, direction: str
) -> dict[str, Any]:
    m = next((x for x in trackable(profile) if x.key == metric), None)
    if not m:
        raise CannotTrack("This measure is not in the data any more, or it is not a total. Goals need a total.")
    if not profile.time_columns:
        raise CannotTrack("This dataset has no date column, so progress over time cannot be measured.")
    t = quote(profile.time_columns[0])
    first, last, gap = await investigator_for(dataset, profile).calendar(profile.time_columns[0])
    live = dataset.source_type in ("postgres", "mysql", "api")
    loaded_on = (dataset.last_refreshed or datetime.now(UTC)).date()
    if live and last >= loaded_on:
        last = loaded_on - timedelta(days=1)  # that day was still being written
    if last < first:
        raise CannotTrack("There is not one full day of data yet.")

    daily_sql = (
        f"SELECT CAST({t} AS DATE) AS day, {m.expression} AS value\nFROM data\n"
        f"WHERE {t} >= {lit(first)} AND {t} < {lit(last + timedelta(days=1))}\nGROUP BY 1\nORDER BY 1"
    )
    res = await query_service.run_sql(dataset, daily_sql, max_rows=20_000)
    found = {date.fromisoformat(str(r[0])[:10]): float(r[1] or 0) for r in res.rows}
    start = period_start(last, grain)
    end = shift(start, grain, 1)
    # A business that never sells on a Saturday is not waiting for Saturday's records.
    over = min(end, loaded_on) if live else end
    while (
        (day := last + timedelta(days=1)) < over and (last - first).days >= LOOKBACK
        and not any(day - timedelta(weeks=n) in found for n in range(1, 5))
    ):
        last = day
    days = [found.get(first + timedelta(days=i), 0.0) for i in range((last - first).days + 1)]
    elapsed = (last - start).days + 1
    left = (end - last).days - 1
    at = max(0, (start - first).days)
    so_far = sum(days[at:])
    label = period_label(start, grain)

    out: dict[str, Any] = {
        "metric_label": m.label, "format": m.format, "currency": profile.currency,
        "period": {"start": start.isoformat(), "end": end.isoformat(), "label": label},
        "as_of": last.isoformat(), "so_far": so_far, "days_left": left, "pct": so_far / target * 100,
        "sql": (
            f"SELECT {m.expression} AS so_far\nFROM data\n"
            f"WHERE {t} >= {lit(start)} AND {t} < {lit(last + timedelta(days=1))}"
        ),
        "daily_sql": daily_sql,
        "days": _running(days[at:], start if start >= first else first),
    }
    if gap > 7 and left:
        # Records come once a month or so. Nothing between them says how the period is going,
        # unless the goal is reached or the limit is passed already.
        out |= {"forecast": None, "low": None, "high": None, "replays": 0}
        if (so_far >= target) if direction == "at_least" else (so_far > target):
            out["status"] = "met" if direction == "at_least" else "missed"
            return out | {"note": _note(out, grain, target, direction)}
        return out | {
            "status": "waiting", "note": f"Records arrive about every {gap} days, too far apart to forecast from.",
        }

    forecast = so_far + _rest(days, len(days), left, (last + timedelta(days=1)).weekday()) if left else so_far
    replays = replay(days, first, start, elapsed, grain) if left else []
    low = high = typical = None
    if len(replays) >= MIN_REPLAYS:
        misses = sorted(abs(r["off_pct"]) for r in replays)
        typical = sum(misses) / len(misses)
        # Wide enough to have held in 8 of 10 replays, rounded towards caution.
        wide = misses[min(len(misses), math.ceil(0.8 * (len(misses) + 1))) - 1] / 100
        low, high = max(so_far, forecast * (1 - wide)), forecast * (1 + wide)
    status = judge(so_far, target, direction, left, forecast, low, high)
    out |= {
        "status": status, "forecast": forecast, "low": low, "high": high,
        "replays": len(replays), "typical_miss_pct": typical,
    }
    if left and status not in ("met", "missed"):
        out["needed"] = _needed(days, first, so_far, target, direction, left)
    out["note"] = _note(out, grain, target, direction)
    return out


def _running(days: list[float], start: date) -> list[dict[str, Any]]:
    total, out = 0.0, []
    for i, v in enumerate(days):
        total += v
        out.append({"day": (start + timedelta(days=i)).isoformat(), "total": total})
    return out


def _needed(days: list[float], first: date, so_far: float, target: float, direction: str, left: int) -> dict[str, Any]:
    per_day = (target - so_far) / left
    recent = days[-LOOKBACK:]
    out: dict[str, Any] = {"per_day": per_day, "recent_per_day": sum(recent) / len(recent)}
    best = best_run(days, left) if direction == "at_least" else None
    if best:
        out |= {
            "best_per_day": best[0] / left, "best_start": (first + timedelta(days=best[1])).isoformat(),
            "beyond_best": per_day > best[0] / left,
        }
    return out


def _note(p: dict[str, Any], grain: str, target: float, direction: str) -> str:
    """The sentence under a goal. Every figure in it is a field of the same record."""
    # Beside a goal of 2,000 orders nobody needs 84.71 a day. Below 10 the decimals still matter.
    whole = 10 if target >= 100 and float(target).is_integer() else 100

    def show(v: float) -> str:
        return format_value(round(v) if abs(v) >= whole else round(v, 2), p["format"], p["currency"])

    up = direction == "at_least"
    if p["status"] == "met" and not p["days_left"]:
        return f"Finished at {show(p['so_far'])}, {'on or above' if up else 'within'} the goal of {show(target)}."
    if p["status"] == "met":
        return f"Reached with {p['days_left']} {'day' if p['days_left'] == 1 else 'days'} left."
    if p["status"] == "missed" and not p["days_left"]:
        return f"Finished at {show(p['so_far'])}, {show(abs(target - p['so_far']))} {'short of' if up else 'over'} the goal."
    if p["status"] == "missed":
        return f"Already {show(p['so_far'] - target)} over the limit."

    miss = "less than 1%" if (p["typical_miss_pct"] or 0) < 1 else f"{p['typical_miss_pct']:.0f}%"
    if p["low"] is None:
        text = (
            f"Heading for about {show(p['forecast'])}. There is not enough history to say how reliable that is: "
            f"{p['replays']} earlier {grain}{'' if p['replays'] == 1 else 's'} to test against, and it takes {MIN_REPLAYS}."
        )
    else:
        text = (
            f"Heading for {show(p['low'])} to {show(p['high'])}. Tested on the last {p['replays']} {grain}s, "
            f"this method was off by {miss} on average."
        )
    n = p["needed"]
    days = "last day" if p["days_left"] == 1 else f"last {p['days_left']} days"
    if not up:
        return f"{text} Staying within the limit leaves {show(n['per_day'])} a day for the {days}; lately it is {show(n['recent_per_day'])}."
    if p["status"] == "on_track":
        return text
    text += f" Reaching the goal takes {show(n['per_day'])} a day for the {days}; lately it is {show(n['recent_per_day'])}."
    if n.get("beyond_best"):
        began = date.fromisoformat(n["best_start"])
        text += f" The best run of that length so far was {show(n['best_per_day'])} a day, from {began.day} {began:%b %Y}."
    return text


# ── Stored goals ──────────────────────────────────────────────────────


_NEWS = {"behind": "warning", "missed": "warning", "met": "info"}


async def update(db: AsyncSession, goal: Goal, dataset: Dataset, profile: Profile, *, announce: bool) -> None:
    """Work a goal out again, and report it once when it falls behind, is reached or is missed.

    What was reported before ends when the goal has another status, period or target. A goal that cannot
    be worked out keeps its finding: that says nothing about how it is going.
    """
    try:
        goal.progress = await measure_progress(
            dataset, profile, metric=goal.metric, grain=goal.grain,  # type: ignore[arg-type]
            target=goal.target, direction=goal.direction,
        )
    except query_service.DataUnavailable:
        raise  # says nothing about the goal, so what was known before stays
    except (CannotTrack, CannotInvestigate, query_service.QueryError) as exc:
        goal.progress = {"status": "broken", "note": str(exc)}
        return
    p = goal.progress
    fingerprint = hashlib.sha256(
        f"{goal.id}|goal|{p['period']['start']}|{p['status']}|{goal.target:g}".encode()
    ).hexdigest()
    reported = (await db.execute(
        select(Insight.id, Insight.fingerprint).where(
            Insight.dataset_id == dataset.id, Insight.kind == "goal", not_replaced(),
            Insight.evidence_data["goal_id"].as_string() == str(goal.id),
        )
    )).all()
    await retire(db, [r.id for r in reported if r.fingerprint != fingerprint])
    if not announce or p["status"] not in _NEWS or any(r.fingerprint == fingerprint for r in reported):
        return
    said = {"behind": "is behind", "missed": "missed", "met": "reached"}[p["status"]]
    db.add(Insight(
        dataset_id=dataset.id, workspace_id=dataset.workspace_id, kind="goal", severity=_NEWS[p["status"]],
        narrative=f"{p['metric_label']} {said} its goal for {_the(p['period']['label'])}. {p['note']}",
        evidence_sql=p["sql"], evidence_data={"goal_id": str(goal.id), "metric_label": p["metric_label"]},
        delivered_via=["in_app"], fingerprint=fingerprint,
    ))


def _the(label: str) -> str:
    return f"the {label}" if label.startswith("week") else label


async def update_all(db: AsyncSession, dataset: Dataset, profile: Profile) -> None:
    goals = list(await db.scalars(select(Goal).where(Goal.dataset_id == dataset.id)))
    for goal in goals:
        await update(db, goal, dataset, profile, announce=True)
    # A goal that was deleted has no status any more.
    about = Insight.evidence_data["goal_id"].as_string()
    gone = await db.scalars(select(Insight.id).where(
        Insight.dataset_id == dataset.id, Insight.kind == "goal", not_replaced(),
        about.not_in([str(g.id) for g in goals]),
    ))
    await retire(db, list(gone))


async def options(db: AsyncSession, dataset: Dataset) -> dict[str, Any]:
    """Measures that can have a goal, with recent totals to choose a target from."""
    from app.services import metrics_service

    profile = build_profile(dataset, await metrics_service.list_metrics(db, dataset.id))
    if not profile.time_columns:
        return {"measures": [], "reason": "This dataset has no date column, so progress over time cannot be measured."}
    wanted = trackable(profile)[:12]
    # The dates are the same for every measure, so each length of period is worked out once.
    scopes = []
    for grain in ("week", "month") if wanted else ():
        inv = investigator_for(dataset, profile)
        try:
            scope, _ = await inv.resolve_scope(metric=wanted[0].key, grain=grain)  # type: ignore[arg-type]
        except query_service.DataUnavailable:
            raise
        except (CannotInvestigate, query_service.QueryError):
            continue
        scopes.append((inv, scope))
    measures = []
    for m in wanted:
        recent: dict[str, Any] = {}
        for inv, scope in scopes:
            try:
                points = await inv.series(replace(scope, measure=m), periods=8)
            except query_service.QueryError:
                continue
            recent[scope.grain] = [
                {"label": period_label(date.fromisoformat(p["period"]), scope.grain), "value": p["value"]}
                for p in points if p["period"] <= scope.current.start.isoformat() and p["value"] is not None
            ][-4:]
        if recent:
            measures.append({
                "key": m.key, "label": m.label, "format": m.format, "currency": profile.currency, "recent": recent,
            })
    return {"measures": measures, "reason": None if measures else "There is not enough history to track a goal yet."}


def as_dict(goal: Goal, dataset_name: str) -> dict[str, Any]:
    return {
        "id": str(goal.id), "dataset_id": str(goal.dataset_id), "dataset_name": dataset_name,
        "metric": goal.metric, "grain": goal.grain, "target": goal.target, "direction": goal.direction,
        "progress": goal.progress, "created_at": goal.created_at.isoformat(),
    }


async def list_goals(db: AsyncSession, workspace_id: Any) -> list[dict[str, Any]]:
    rows = await db.execute(
        select(Goal, Dataset.name).join(Dataset, Dataset.id == Goal.dataset_id)
        .where(Goal.workspace_id == workspace_id).order_by(Goal.created_at)
    )
    return [as_dict(g, name) for g, name in rows.all()]
