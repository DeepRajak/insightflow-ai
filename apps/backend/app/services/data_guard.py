"""Notice when the data itself changed, before anyone reads a figure built on it.

Every load leaves a small snapshot: the shape of each column, and the totals of finished
periods. The next load is compared with it. That catches the quiet failures: a renamed
column, half the rows missing, a field that went blank, and history that was restated
after it had been reported.

No model is involved, and a snapshot never holds rows or values of private columns.
"""
from __future__ import annotations

import difflib
import hashlib
import json
from datetime import UTC, date, datetime
from typing import Any

from sqlalchemy import delete, func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.insight import Insight
from app.models.monitoring import DatasetSnapshot
from app.models.query import Query
from app.services import metrics_service, privacy, query_service
from app.services.profile import (
    Profile,
    choose_grain,
    format_value,
    humanise,
    period_label,
    period_start,
    quote,
)
from app.utils.text import plural

KEEP = 30
_LABELS = 60  # categories with more values than this change all the time
_TRACKED = 3
_ORDER = {"critical": 0, "warning": 1, "info": 2}
_TYPE_NAMES = {"numeric": "numbers", "datetime": "dates", "boolean": "true or false", "categorical": "text"}


# ── Taking a snapshot ─────────────────────────────────────────────────


async def take(dataset: Dataset, profile: Profile) -> dict[str, Any]:
    hidden = privacy.hidden_columns(dataset)
    columns: dict[str, Any] = {}
    newest = None
    for c in (dataset.eda_report or {}).get("columns", []):
        if c["name"] in profile.time_columns[:1] and c.get("date_max"):
            newest = str(c["date_max"])[:10]
        shape = {"type": c.get("type"), "blank_pct": round(c.get("null_pct") or 0, 2), "unique": c.get("unique_count") or 0}
        if c.get("type") == "numeric" and c["name"] not in hidden and c.get("mean") is not None:
            shape["range"] = [c["min"], c["mean"], c["max"]]
        if c.get("type") == "categorical" and shape["unique"] <= _LABELS and c["name"] not in hidden:
            name = quote(c["name"])
            counts = await query_service.run_sql(
                dataset,
                f"SELECT CAST({name} AS VARCHAR), COUNT(*) FROM data WHERE {name} IS NOT NULL GROUP BY 1 ORDER BY 2 DESC, 1",
            )
            shape["values"] = dict(counts.rows)
        columns[c["name"]] = shape
    limit = (dataset.cleaning_report or {}).get("row_limit")
    return {
        "columns": columns, "limited": bool(limit), "newest_first": bool(limit and limit.get("newest_first")),
        "history": await _history(dataset, profile), "newest": newest,
    }


async def _history(dataset: Dataset, profile: Profile) -> dict[str, Any]:
    """Totals per finished period for the main measures, so a later load can be held against them."""
    measures = [m for m in profile.measures if m.kind == "sum"][:_TRACKED]
    if not profile.time_columns or not measures:
        return {}
    column = profile.time_columns[0]
    t = quote(column)
    span = (await query_service.run_sql(
        dataset, f"SELECT CAST(MIN({t}) AS DATE), CAST(MAX({t}) AS DATE) FROM data"
    )).rows[0]
    if not span[0]:
        return {}
    first, last = date.fromisoformat(span[0]), date.fromisoformat(span[1])
    grain = choose_grain(first, last)
    res = await query_service.run_sql(
        dataset,
        f"SELECT CAST(date_trunc('{grain}', {t}) AS DATE) AS period, "
        + ", ".join(m.expression for m in measures)
        + f" FROM data WHERE {t} IS NOT NULL GROUP BY 1 ORDER BY 1 DESC LIMIT 60",
    )
    current = period_start(last, grain).isoformat()
    return {
        "time_column": column, "grain": grain, "first": first.isoformat(), "current": current,
        "measures": {
            m.key: {
                "label": m.label, "format": m.format, "currency": profile.currency, "expression": m.expression,
                # The latest period may still be filling up, so it is not history yet.
                "totals": {r[0]: r[i + 1] for r in res.rows if r[0] != current and r[i + 1] is not None},
            }
            for i, m in enumerate(measures)
        },
    }


# ── Comparing two ─────────────────────────────────────────────────────


def _change(kind: str, severity: str, text: str, **detail: Any) -> dict[str, Any]:
    return {"kind": kind, "severity": severity, "text": text, **detail}


def _likely_new_name(name: str, was: dict[str, Any], added: dict[str, dict[str, Any]]) -> str | None:
    """A column that left and one that arrived, holding the same thing."""
    def score(other: str) -> float:
        now = added[other]
        if now["type"] != was["type"] or abs(now["blank_pct"] - was["blank_pct"]) > 10:
            return 0.0
        old_values, new_values = set(was.get("values") or ()), set(now.get("values") or ())
        if old_values and new_values:
            return len(old_values & new_values) / len(old_values | new_values)
        sizes = sorted((was["unique"] or 1, now["unique"] or 1))
        alike = difflib.SequenceMatcher(None, name, other).ratio()
        if "range" in was and "range" in now:
            width = (was["range"][2] - was["range"][0]) or abs(was["range"][1]) or 1
            apart = max(abs(a - b) for a, b in zip(was["range"], now["range"], strict=True)) / width
            return 0.0 if apart > 0.2 else 0.8 * sizes[0] / sizes[1] + 0.2 * alike
        return 0.5 * sizes[0] / sizes[1] + 0.5 * alike

    best = max(added, key=score, default=None)
    return best if best and score(best) >= 0.7 else None


def _columns(old: dict[str, Any], new: dict[str, Any], used: set[str]) -> list[dict[str, Any]]:
    out = []
    before, now = old["columns"], new["columns"]
    added = {n: c for n, c in now.items() if n not in before}
    for name, was in before.items():
        matters = name in used
        if name not in now:
            renamed = _likely_new_name(name, was, added)
            if renamed:
                added.pop(renamed)
            out.append(_change(
                "column_gone", "critical" if matters else "warning",
                f'The column "{name}" is gone.' + (f' It looks like it is now called "{renamed}".' if renamed else "")
                + (" Your definitions or main figures use it." if matters else ""),
                column=name, renamed_to=renamed,
            ))
            continue
        is_now = now[name]
        if was["type"] != is_now["type"]:
            out.append(_change(
                "type_changed", "critical" if matters else "warning",
                f"{humanise(name)} used to hold {_TYPE_NAMES.get(was['type'], was['type'])} and now holds "
                f"{_TYPE_NAMES.get(is_now['type'], is_now['type'])}.", column=name,
            ))
            continue
        a, b = was["blank_pct"], is_now["blank_pct"]
        if b - a >= 10 and b >= 2 * a:
            out.append(_change(
                "blanks", "critical" if matters and b - a >= 30 else "warning",
                f"{humanise(name)} is blank in {b:.0f}% of rows, up from {a:.0f}%.", column=name,
            ))
        if "values" in was and "values" in is_now:
            out += _labels(name, was["values"], is_now["values"], filled=1 - a / 100)
    if added:
        names = ", ".join(list(added)[:4]) + (f" and {len(added) - 4} more" if len(added) > 4 else "")
        out.append(_change("column_new", "info", f"{plural(len(added), 'new column')}: {names}.", columns=list(added)))
    return out


def _labels(column: str, was: dict[str, int], now: dict[str, int], *, filled: float) -> list[dict[str, Any]]:
    """`filled` is the part of the rows that had a value."""
    out = []
    total = sum(was.values()) or 1
    fresh = [v for v in now if v not in was]
    for value in fresh[:3]:
        twin = difflib.get_close_matches(value.lower(), [v.lower() for v in was], n=1, cutoff=0.75)
        original = next((v for v in was if twin and v.lower() == twin[0]), None)
        if original and len(value) > 3 and now[value] < was[original]:
            out.append(_change(
                "label_typo", "warning",
                f'{humanise(column)} has a new value, "{value}", in {plural(now[value], "row")}. '
                f'It looks like a misspelling of "{original}".', column=column,
            ))
    known = len([c for c in out if c["kind"] == "label_typo"])
    if len(fresh) > known:
        shown = ", ".join(f'"{v}"' for v in fresh[:3])
        out.append(_change(
            "label_new", "info", f"{humanise(column)} has {plural(len(fresh), 'new value')}: {shown}.", column=column,
        ))
    for value, count in was.items():
        if value not in now and count / total >= 0.05:
            out.append(_change(
                "label_gone", "warning",
                f'"{value}" no longer appears in {humanise(column).lower()}. It was {count / total * filled * 100:.0f}% of rows.',
                column=column,
            ))
    return out


def _volume(old_rows: int, new_rows: int, limited: bool) -> list[dict[str, Any]]:
    if limited or not old_rows or new_rows >= 0.8 * old_rows:
        return []
    lost = (old_rows - new_rows) / old_rows * 100
    return [_change(
        "rows_dropped", "critical" if lost >= 50 else "warning",
        f"There are {new_rows:,} rows, down {lost:.0f}% from {old_rows:,} at the last load.",
    )]


def _restated(old: dict[str, Any], new: dict[str, Any]) -> list[dict[str, Any]]:
    """Totals for finished periods that are different now from when they were first loaded."""
    a, b = old.get("history") or {}, new.get("history") or {}
    if not a or not b or (a["time_column"], a["grain"]) != (b["time_column"], b["grain"]):
        return []
    if (old["limited"] and not old["newest_first"]) or (new["limited"] and not new["newest_first"]):
        return []  # an arbitrary slice of the table: its totals say nothing
    grain = a["grain"]
    # A cut-off table starts part way through a period, and starts later each time.
    from_period = max(a["first"], b["first"]) if old["limited"] or new["limited"] else ""
    out = []
    for key, was in a["measures"].items():
        now = b["measures"].get(key)
        if not now or now["expression"] != was["expression"]:
            continue  # the definition changed, which is a decision and not a data problem
        recent = sorted(was["totals"])[-2:]
        moved = []
        for period, before in was["totals"].items():
            # The period a load ends in is not finished, so it is left out of that load's totals.
            if period <= from_period or period == b.get("current"):
                continue
            after = now["totals"].get(period, 0) if period >= min(now["totals"], default="9") else None
            if after is None:
                continue
            pct = (after - before) / abs(before) * 100 if before else None
            # A few late records for the newest periods are normal.
            if abs(pct) >= (5 if period in recent else 0.5) if pct is not None else after:
                moved.append((period, before, after, pct))
        if not moved:
            continue
        moved.sort(key=lambda m: -abs(m[2] - m[1]))
        period, before, after, pct = moved[0]
        name = period_label(date.fromisoformat(period), grain)
        name = f"the {name}" if grain == "week" else name

        def money(v: float, was: dict[str, Any] = was) -> str:
            return format_value(v, was["format"], was["currency"])

        text = f"{was['label']} for {name} was {money(before)} at the last load and is now {money(after)}"
        text += "." if pct is None else f" ({pct:+.1f}%)."
        if len(moved) > 1:
            text += f" {plural(len(moved) - 1, f'other past {grain}')} changed too."
        out.append(_change(
            "restated", "critical" if pct is None or abs(pct) >= 10 else "warning", text, metric=key,
            periods=[{"period": p, "before": x, "after": y, "change_pct": z} for p, x, y, z in moved[:12]],
        ))
    # Rows and revenue usually move together. The first is the measure that matters most.
    return out[:1] if out else []


def compare(old: dict[str, Any], new: dict[str, Any], *, rows: tuple[int, int], used: set[str]) -> list[dict[str, Any]]:
    changes = [
        *_volume(*rows, limited=old["limited"] or new["limited"]),
        *_columns(old, new, used),
        *_restated(old, new),
    ]
    return sorted(changes, key=lambda c: _ORDER[c["severity"]])


# ── Things people rely on ─────────────────────────────────────────────


async def _retest(db: AsyncSession, dataset: Dataset, metrics: list[Any]) -> list[dict[str, Any]]:
    """Run the definitions and verified answers again. A test nobody has to write."""
    out = []
    for m in metrics:
        problem = await metrics_service.check_expression(dataset, m.kind, m.expression)
        if problem:
            out.append(_change("definition_broken", "critical",
                               f"The definition of {m.name} no longer runs on this data.", metric=m.name))
    rows = await db.execute(
        select(Query.id, Query.input_text, Query.generated_sql, Query.evidence)
        .where(Query.dataset_id == dataset.id, Query.verified_at.is_not(None)).limit(20)
    )
    for q in rows:
        if not q.generated_sql:
            continue
        had_rows = (q.evidence or {}).get("rows_returned", 1) > 0
        try:
            res = await query_service.run_untrusted_sql(dataset, q.generated_sql, max_rows=5)
        except query_service.QueryError:
            text = f'The verified answer to "{q.input_text}" no longer runs.'
        else:
            if res.rows or not had_rows:
                continue
            text = f'The verified answer to "{q.input_text}" now finds nothing.'
        out.append(_change("answer_broken", "critical", text, query_id=str(q.id)))
    return out


def _columns_used(metrics: list[Any], profile: Profile, names: list[str]) -> set[str]:
    text = " ".join([*(m.expression for m in metrics), *(m.expression for m in profile.measures[:4])])
    return {n for n in names if quote(n) in text or privacy.mentions(text, [n])} | set(profile.time_columns[:1])


async def check(
    db: AsyncSession, dataset: Dataset, profile: Profile, metrics: list[Any]
) -> list[dict[str, Any]]:
    """Snapshot this load, compare it with the last one, and report what changed. The caller commits."""
    last = await db.scalar(
        select(DatasetSnapshot).where(DatasetSnapshot.dataset_id == dataset.id)
        .order_by(DatasetSnapshot.loaded_at.desc()).limit(1)
    )
    state = await take(dataset, profile) | {"compared": bool(last)}
    rows = dataset.row_count or 0
    changes: list[dict[str, Any]] = []
    known: set[str] = set()
    if last:
        used = _columns_used(metrics, profile, list(last.state["columns"]))
        # The profile only knows the new columns, so keep what the last load was measured by.
        used |= {last.state["history"]["time_column"]} if last.state.get("history") else set()
        changes = compare(last.state, state, rows=(last.row_count, rows), used=used)
        changes = sorted([*changes, *await _retest(db, dataset, metrics)], key=lambda c: _ORDER[c["severity"]])
        # A definition that broke last week is still broken today, and was reported then.
        known = {c["text"] for c in last.changes or [] if c["kind"] in ("definition_broken", "answer_broken")}
    db.add(DatasetSnapshot(
        dataset_id=dataset.id, loaded_at=dataset.last_refreshed or datetime.now(UTC),
        row_count=rows, state=state, changes=changes,
    ))
    await _prune(db, dataset)
    _report(db, dataset, [c for c in changes if c["text"] not in known])
    return changes


async def _prune(db: AsyncSession, dataset: Dataset) -> None:
    old = await db.scalars(
        select(DatasetSnapshot.id).where(DatasetSnapshot.dataset_id == dataset.id)
        .order_by(DatasetSnapshot.loaded_at.desc()).offset(KEEP)
    )
    ids = list(old)
    if ids:
        await db.execute(delete(DatasetSnapshot).where(DatasetSnapshot.id.in_(ids)))


def _report(db: AsyncSession, dataset: Dataset, changes: list[dict[str, Any]]) -> None:
    """One finding per load, however many things changed. New columns alone are not news."""
    serious = [c for c in changes if c["severity"] != "info"]
    if not serious:
        return
    more = len(serious) - 1
    db.add(Insight(
        dataset_id=dataset.id, workspace_id=dataset.workspace_id, kind="data_change",
        severity=serious[0]["severity"],
        narrative=serious[0]["text"] + (f" {plural(more, 'other thing')} changed in the data too." if more else ""),
        evidence_data={"changes": serious[:10]},
        delivered_via=["in_app"],
        fingerprint=hashlib.sha256(
            f"{dataset.id}|guard|{json.dumps(serious, sort_keys=True, default=str)}".encode()
        ).hexdigest(),
    ))


async def latest(db: AsyncSession, dataset_id: Any) -> DatasetSnapshot | None:
    return await db.scalar(
        select(DatasetSnapshot).where(DatasetSnapshot.dataset_id == dataset_id)
        .order_by(DatasetSnapshot.loaded_at.desc()).limit(1)
    )


async def history(db: AsyncSession, dataset_id: Any, limit: int = 10) -> list[Any]:
    """Recent loads with `loaded_at`, `row_count`, `changes` and `compared`, without what was compared."""
    rows = await db.execute(
        select(
            DatasetSnapshot.loaded_at, DatasetSnapshot.row_count, DatasetSnapshot.changes,
            DatasetSnapshot.state["compared"].as_boolean().label("compared"),
        )
        .where(DatasetSnapshot.dataset_id == dataset_id)
        .order_by(DatasetSnapshot.loaded_at.desc()).limit(limit)
    )
    return list(rows)


async def at_last_load(db: AsyncSession, dataset_ids: list[Any]) -> dict[Any, dict[str, Any]]:
    """For each dataset: the newest date in it, and the most serious thing that changed."""
    last = (
        select(DatasetSnapshot.dataset_id, func.max(DatasetSnapshot.loaded_at).label("loaded_at"))
        .where(DatasetSnapshot.dataset_id.in_(dataset_ids)).group_by(DatasetSnapshot.dataset_id).subquery()
    )
    rows = await db.execute(
        select(
            DatasetSnapshot.dataset_id, DatasetSnapshot.changes,
            DatasetSnapshot.state["newest"].as_string().label("newest"),
        ).join(last, (last.c.dataset_id == DatasetSnapshot.dataset_id) & (last.c.loaded_at == DatasetSnapshot.loaded_at))
    )
    return {
        r.dataset_id: {
            "newest_date": r.newest,
            "changed": {
                "severity": r.changes[0]["severity"], "text": r.changes[0]["text"], "more": len(r.changes) - 1,
            } if r.changes else None,
        }
        for r in rows
    }


def as_investigation_check(snapshot: DatasetSnapshot | None, metric: str) -> dict[str, Any] | None:
    """An investigation should doubt the data before it believes the change."""
    if not snapshot or not snapshot.state.get("compared"):
        return None
    bad = [
        c for c in snapshot.changes or []
        if c["severity"] != "info" and (c["kind"] != "restated" or c.get("metric") == metric)
    ]
    title = "Did the data itself change?"
    if not bad:
        return {"id": "guard", "title": title, "status": "pass", "evidence": None,
                "detail": "No. Nothing that matters differs from the load before."}
    more = f" So did {plural(len(bad) - 1, 'other thing')}." if len(bad) > 1 else ""
    return {"id": "guard", "title": title, "status": "warn", "evidence": None, "detail": f"Yes. {bad[0]['text']}{more}"}
