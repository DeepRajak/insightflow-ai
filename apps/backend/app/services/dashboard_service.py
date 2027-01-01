"""What a dashboard shows: charts re-run on the current data, and figures from the pulse.

A chart starts as the answer to a question. That answer stays as it was, because its
receipt describes it. When the dataset is loaded again, the saved SQL is run once on the
new data and the result is kept beside the original, in `result_data["current"]`.
"""
from __future__ import annotations

import asyncio
import hashlib
import json
import logging
import secrets
import time
import uuid
from collections import OrderedDict
from collections.abc import Collection, Iterable
from datetime import UTC, datetime, timedelta
from typing import Any
from weakref import WeakValueDictionary

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import Dashboard
from app.models.dataset import Dataset, Metric
from app.models.query import Query
from app.services import privacy, query_service
from app.services.ai import periods
from app.services.profile import humanise

logger = logging.getLogger(__name__)

KINDS = ("chart", "kpi_card", "text")
SIZES = (3, 4, 6, 8, 12)  # columns out of twelve
MAX_WIDGETS = 60
MAX_TITLE = 200
MAX_CONFIG = 12_000

# One refresh at a time for a dataset, however many people have a page open. Other datasets do not wait for it.
_refreshing: WeakValueDictionary[uuid.UUID, asyncio.Lock] = WeakValueDictionary()
# A dataset that could not be loaded is left alone for a while, or every visit would try again.
_RETRY_AFTER_S = 600
_resting: dict[uuid.UUID, float] = {}
# The days behind an answer that does not say them itself, by answer and load.
_days: OrderedDict[tuple[uuid.UUID, str | None], list[str] | None] = OrderedDict()
_DAYS_KEPT = 500


class BadLayout(ValueError):
    """The message is safe to show."""


def _aware(value: datetime) -> datetime:
    return value if value.tzinfo else value.replace(tzinfo=UTC)


def _uuid(value: Any) -> uuid.UUID | None:
    try:
        return uuid.UUID(str(value))
    except ValueError:
        return None


# ── The layout ────────────────────────────────────────────────────────


def known_widgets(layout: list[Any] | None) -> list[dict[str, Any]]:
    """Older dashboards can hold filter widgets, which never worked."""
    return [w for w in layout or [] if isinstance(w, dict) and w.get("type") in KINDS]


def _clean_config(kind: str, given: Any) -> dict[str, Any]:
    # The database refuses the character zero.
    config = {k: v.replace("\x00", "") if isinstance(v, str) else v for k, v in given.items()} \
        if isinstance(given, dict) else {}
    if any(isinstance(config.get(k), str) and len(config[k]) > MAX_TITLE for k in ("title", "label")):
        raise BadLayout(f"A title can hold up to {MAX_TITLE} characters. Shorten it, then save again.")
    if len(json.dumps(config, ensure_ascii=False)) > MAX_CONFIG:
        raise BadLayout(f"A note can hold up to {MAX_CONFIG - 2_000:,} characters. Shorten it, then save again.")
    # Without a measure it is a number typed in by hand, from before figures followed the data.
    if kind == "kpi_card" and ("dataset_id" in config or "measure" in config):
        dataset_id, measure = _uuid(config.get("dataset_id")), config.get("measure")
        if not dataset_id or not isinstance(measure, str) or not measure:
            raise BadLayout("Choose a dataset and a measure for each figure, then save again.")
        config["dataset_id"] = str(dataset_id)
    return config


def _check_length(layout: list[Any]) -> None:
    if len(layout) > MAX_WIDGETS:
        raise BadLayout(f"A dashboard can hold up to {MAX_WIDGETS} items.")


def clean_layout(layout: list[Any]) -> list[dict[str, Any]]:
    """Check a layout sent by a browser, and keep only what belongs in it. Raises BadLayout."""
    _check_length(layout)
    out: list[dict[str, Any]] = []
    seen: set[str] = set()
    for w in layout:
        if not isinstance(w, dict) or w.get("type") not in KINDS:
            raise BadLayout("This dashboard holds something that is not a chart, a figure or a note. Remove it, then save again.")
        name = w.get("id")
        if not isinstance(name, str) or not name.isprintable() or not 0 < len(name) <= 64 or name in seen:
            name = f"w-{uuid.uuid4().hex[:12]}"
        seen.add(name)
        clean: dict[str, Any] = {"id": name, "type": w["type"], "size": w["size"] if w.get("size") in SIZES else 6}
        if w["type"] == "chart":
            query_id = _uuid(w.get("query_id"))
            if not query_id:
                raise BadLayout("One of the charts has no saved answer behind it. Remove it, then save again.")
            clean["query_id"] = str(query_id)
        if w["type"] != "chart" or w.get("config"):
            clean["config"] = _clean_config(w["type"], w.get("config"))
        out.append(clean)
    return out


def _chart_ids(layout: Iterable[dict[str, Any]]) -> set[uuid.UUID]:
    return {i for w in layout if w["type"] == "chart" and (i := _uuid(w.get("query_id")))}


def with_chart(stored: list[Any] | None, query_id: uuid.UUID) -> list[dict[str, Any]] | None:
    """The layout with this answer at the end, or None when it is on there already. Raises BadLayout.

    The rest stays as it was stored: a chart whose answer is gone must not be in the way.
    """
    layout = known_widgets(stored)
    if query_id in _chart_ids(layout):
        return None
    longer = [*layout, *clean_layout([{"type": "chart", "query_id": query_id}])]
    _check_length(longer)
    return longer


def _measure_of(widget: dict[str, Any]) -> tuple[uuid.UUID, str] | None:
    config = widget.get("config") or {}
    dataset_id = _uuid(config.get("dataset_id"))
    if widget["type"] != "kpi_card" or not dataset_id or not config.get("measure"):
        return None
    return dataset_id, str(config["measure"])


def _measures(layout: Iterable[dict[str, Any]]) -> set[tuple[uuid.UUID, str]]:
    return {m for w in layout if (m := _measure_of(w))}


async def check_sources(
    db: AsyncSession, layout: list[dict[str, Any]], before: list[dict[str, Any]], workspace_id: uuid.UUID
) -> None:
    """Every new chart and figure must come from this workspace. Raises BadLayout.

    One that was already there may have lost its data since. It stays, shown as missing,
    until someone removes it.
    """
    charts = _chart_ids(layout) - _chart_ids(before)
    if charts:
        mine = await db.scalars(
            select(Query.id).join(Dataset, Dataset.id == Query.dataset_id)
            .where(Dataset.workspace_id == workspace_id, Query.id.in_(charts))
        )
        if charts - set(mine):
            raise BadLayout("One of the charts is not in this workspace any more. Remove it, then save again.")
    datasets = {d for d, _ in _measures(layout)} - {d for d, _ in _measures(before)}
    if datasets:
        mine = await db.scalars(
            select(Dataset.id).where(Dataset.workspace_id == workspace_id, Dataset.id.in_(datasets))
        )
        if datasets - set(mine):
            raise BadLayout("One of the figures uses a dataset that is not in this workspace. Remove it, then save again.")


# ── How far the data goes ─────────────────────────────────────────────


def _iso(value: datetime | None) -> str | None:
    return _aware(value).isoformat() if value else None


def _oldest(dates: Iterable[str | None]) -> str | None:
    """A date and a time compare correctly as text, because both start with the day."""
    return min((d for d in dates if d), default=None)


async def data_dates(
    db: AsyncSession, dataset_ids: Collection[uuid.UUID], workspace_id: uuid.UUID
) -> dict[uuid.UUID, str | None]:
    """The last date in each dataset, as YYYY-MM-DD. The time it was loaded, when it has no dates."""
    rows = (await db.execute(
        select(
            Dataset.id, Dataset.last_refreshed, Dataset.schema_info,
            Dataset.pulse["time_column"].as_string().label("time_column"),
        ).where(Dataset.workspace_id == workspace_id, Dataset.id.in_(dataset_ids))
    )).all()
    out = {r.id: _iso(r.last_refreshed) for r in rows}
    # The statistics can be large, so only the one value is read. They list the columns in schema order.
    at = {}
    for r in rows:
        names = [c["name"] for c in (r.schema_info or {}).get("columns", [])]
        if r.time_column in names:
            at[r.id] = (names.index(r.time_column), r.time_column)
    if not at:
        return out
    places = sorted({place for place, _ in at.values()})
    values = [
        Dataset.eda_report[("columns", place, key)].as_string().label(f"{key}_{place}")
        for place in places for key in ("name", "date_max")
    ]
    for r in await db.execute(select(Dataset.id, *values).where(Dataset.id.in_(at))):
        place, column = at[r.id]
        last = getattr(r, f"date_max_{place}")
        if last and getattr(r, f"name_{place}") == column:
            out[r.id] = last[:10]
    return out


# ── The list ──────────────────────────────────────────────────────────


def _title(widget: dict[str, Any], answer: Any = None) -> str | None:
    """What a widget is called. `answer` is the stored query behind a chart."""
    config = widget.get("config") or {}
    if widget["type"] == "chart":
        # A query typed into the SQL editor has its SQL as the question.
        asked = ("A query" if answer.type == "sql" else answer.input_text) if answer else None
        return config.get("title") or answer and (answer.chart_config or {}).get("title") or asked
    measure = _measure_of(widget)
    return config.get("label") or (humanise(measure[1]) if measure else config.get("title"))


def version(d: Dashboard) -> str:
    """Changes with the name or the layout, and not when the dashboard is shared."""
    return hashlib.sha256(json.dumps([d.name, d.layout_json], sort_keys=True).encode()).hexdigest()[:16]


async def list_items(db: AsyncSession, boards: list[Dashboard], workspace_id: uuid.UUID) -> list[dict[str, Any]]:
    """Dashboards as the list shows them: what is on each, and how old its data is."""
    layouts = {d.id: known_widgets(d.layout_json) for d in boards}
    widgets = [w for layout in layouts.values() for w in layout]
    answers: dict[uuid.UUID, Any] = {}
    if charts := _chart_ids(widgets):
        rows = await db.execute(
            select(Query.id, Query.type, Query.input_text, Query.chart_config, Query.dataset_id)
            .join(Dataset, Dataset.id == Query.dataset_id)
            .where(Dataset.workspace_id == workspace_id, Query.id.in_(charts))
        )
        answers = {r.id: r for r in rows}
    datasets = {r.dataset_id for r in answers.values()} | {d for d, _ in _measures(widgets)}
    until = await data_dates(db, datasets, workspace_id) if datasets else {}

    out = []
    for d in boards:
        shows, dates = [], []
        for w in layouts[d.id]:
            answer = answers.get(_uuid(w.get("query_id"))) if w["type"] == "chart" else None  # type: ignore[arg-type]
            measure = _measure_of(w)
            source = answer.dataset_id if answer else measure[0] if measure else None
            dates.append(until.get(source))  # type: ignore[arg-type]
            if title := _title(w, answer):
                shows.append(str(title)[:MAX_TITLE])
        out.append({
            "id": str(d.id),
            "name": d.name,
            "version": version(d),
            "layout_json": layouts[d.id],
            "is_public": shared(d),
            "public_slug": d.public_slug if shared(d) else None,
            "share_expires_at": _iso(d.share_expires_at) if shared(d) else None,
            "share_queries": bool(d.share_queries),
            "shows": shows,
            "as_of": _oldest(dates),
            "created_at": d.created_at.isoformat(),
            "updated_at": d.updated_at.isoformat(),
        })
    return out


async def boards_using(db: AsyncSession, dataset_id: uuid.UUID, workspace_id: uuid.UUID) -> list[Any]:
    """Name and id of each dashboard that shows an answer or a measure of this dataset, newest first."""
    boards = (await db.execute(
        select(Dashboard.id, Dashboard.name, Dashboard.layout_json)
        .where(Dashboard.workspace_id == workspace_id).order_by(Dashboard.created_at.desc())
    )).all()
    layouts = {d.id: known_widgets(d.layout_json) for d in boards}
    charts = {i for layout in layouts.values() for i in _chart_ids(layout)}
    answers = set(await db.scalars(
        select(Query.id).where(Query.dataset_id == dataset_id, Query.id.in_(charts))
    )) if charts else set()
    return [
        d for d in boards
        if answers & _chart_ids(layouts[d.id]) or any(source == dataset_id for source, _ in _measures(layouts[d.id]))
    ]


# ── Private columns ───────────────────────────────────────────────────


async def _expressions(db: AsyncSession, dataset_ids: Collection[uuid.UUID]) -> dict[tuple[uuid.UUID, str], str]:
    rows = await db.execute(
        select(Metric.dataset_id, Metric.name, Metric.expression).where(Metric.dataset_id.in_(dataset_ids))
    )
    return {(r.dataset_id, r.name): r.expression for r in rows}


def _private_measure(measure: str, expression: str | None, hidden: list[str]) -> bool:
    """A measure is named after its column, or defined by the team."""
    return measure in hidden or bool(hidden) and privacy.exposes(expression or "", hidden)


async def private_widgets(
    db: AsyncSession,
    layout: list[dict[str, Any]],
    workspace_id: uuid.UUID,
    *,
    of: tuple[uuid.UUID, Collection[str]] | None = None,
) -> list[str]:
    """Names of the charts and figures that a visitor may not see, because they show a private column.

    `of` asks about certain columns of one dataset, instead of everything private.
    """
    def hidden(row: Any) -> list[str]:
        if of:
            return list(of[1]) if row.dataset_id == of[0] else []
        return privacy.marked_columns(row)

    private: dict[Any, Any] = {}  # what a widget points at, to the stored query if it has one
    marks = (Dataset.id.label("dataset_id"), Dataset.sensitive_columns, Dataset.schema_info)
    if charts := _chart_ids(layout):
        rows = await db.execute(
            select(
                Query.id, Query.type, Query.input_text, Query.chart_config, Query.generated_sql, *marks,
                Query.result_data["columns"].label("asked"),
                Query.result_data["current"]["columns"].label("current"),
            ).join(Dataset, Dataset.id == Query.dataset_id)
            .where(Dataset.workspace_id == workspace_id, Query.id.in_(charts))
        )
        for r in rows:
            columns = [*(r.asked or []), *(r.current or [])]
            if privacy.shows_private(r.generated_sql, {"columns": columns}, hidden(r)):
                private[r.id] = r
    if measures := _measures(layout):
        ids = {d for d, _ in measures}
        rows = await db.execute(select(*marks).where(Dataset.workspace_id == workspace_id, Dataset.id.in_(ids)))
        columns_of = {r.dataset_id: hidden(r) for r in rows}
        expressions = await _expressions(db, ids)
        private |= {
            m: None for m in measures if _private_measure(m[1], expressions.get(m), columns_of.get(m[0], []))
        }
    points_at = [(w, _measure_of(w) or _uuid(w.get("query_id"))) for w in layout]
    return [_title(w, private[at]) or "A chart" for w, at in points_at if at in private]


# ── The public link ───────────────────────────────────────────────────


def is_open() -> Any:
    """The condition for a dashboard whose link works right now."""
    return Dashboard.is_public.is_(True) & (
        Dashboard.share_expires_at.is_(None) | (Dashboard.share_expires_at > datetime.now(UTC))
    )


def shared(d: Dashboard) -> bool:
    return bool(d.is_public) and (d.share_expires_at is None or _aware(d.share_expires_at) > datetime.now(UTC))


def open_link(d: Dashboard, *, days: int | None, include_queries: bool) -> None:
    """A new address each time, so a link that was closed never opens again."""
    d.is_public, d.public_slug = True, secrets.token_urlsafe(18)
    d.share_expires_at = datetime.now(UTC) + timedelta(days=days) if days else None
    d.share_queries = include_queries


def close_link(d: Dashboard) -> None:
    d.is_public, d.public_slug, d.share_expires_at, d.share_queries = False, None, None, None


# ── Charts on current data ────────────────────────────────────────────


def _needs_refresh(q: Any, ds: Any) -> bool:
    """The dataset was loaded after this answer, or no rows were kept, and its SQL has not been tried on that load."""
    if not q.generated_sql or not ds.last_refreshed or ds.eda_status != "done":
        return False
    if _resting.get(ds.id, 0) > time.monotonic():
        return False
    loaded = _aware(ds.last_refreshed)
    return (not _has_rows(q) or _data_time(q, loaded) < loaded) and _tried(q) != loaded.isoformat()


def _has_rows(q: Any) -> bool:
    """A query typed by hand is stored without them, and an old answer loses them, see stored_answers.py."""
    stored = q.result_data or {}
    return "rows" in stored or "rows" in (stored.get("current") or {})


def _tried(q: Any) -> str | None:
    return ((q.result_data or {}).get("current") or {}).get("tried")


def _data_time(q: Any, loaded: datetime | None) -> datetime:
    """When the data behind the original answer was loaded, as near as we know."""
    if q.data_loaded_at:
        return _aware(datetime.fromisoformat(q.data_loaded_at))
    asked = _aware(q.created_at)
    return loaded if loaded and loaded <= asked else asked


def _is_refreshing(dataset_id: uuid.UUID) -> bool:
    lock = _refreshing.get(dataset_id)
    return lock is not None and lock.locked()


async def _refresh(db: AsyncSession, query_ids: list[uuid.UUID]) -> None:
    """Run saved queries on the newest load, and keep the results for the next view."""
    for query_id in query_ids:
        dataset_id = await db.scalar(select(Query.dataset_id).where(Query.id == query_id))
        await db.commit()  # hand the connection back while this one waits
        if dataset_id:
            async with _refreshing.setdefault(dataset_id, asyncio.Lock()):
                await _refresh_one(db, query_id)


async def _refresh_one(db: AsyncSession, query_id: uuid.UUID) -> None:
    q = await db.get(Query, query_id, populate_existing=True)
    ds = await db.get(Dataset, q.dataset_id, populate_existing=True) if q else None
    if not q or not ds:
        return
    original = q.result_data or {}
    # Someone else may have done it while this one waited.
    if ds.eda_status != "done" or _tried(q) == _iso(ds.last_refreshed) or _resting.get(ds.id, 0) > time.monotonic():
        return
    sql = q.generated_sql or ""
    await db.commit()  # hand the connection back while the query runs
    current = dict(original.get("current") or {})
    try:
        res = await query_service.run_untrusted_sql(ds, sql)
    except query_service.Busy:
        return  # the next view tries again
    except Exception as exc:
        if not isinstance(exc, query_service.QueryError) or isinstance(exc, query_service.DataUnavailable):
            logger.warning("Could not load %s to refresh its charts: %s", ds.id, exc)
            _resting[ds.id] = time.monotonic() + _RETRY_AFTER_S
            return
        # The last good result stays, with its own date.
        logger.info("Saved chart %s no longer runs on %s: %s", query_id, ds.id, str(exc)[:200])
    else:
        until = (await data_dates(db, [ds.id], ds.workspace_id)).get(ds.id)
        await db.commit()
        current = {
            **res.to_store(), "as_of": until, "covers": await _days_behind(ds, sql),
        }
    loaded = _iso(ds.last_refreshed)  # running it can load the data first
    q.result_data = {**original, "current": {**current, "tried": loaded}}
    await db.commit()


async def _days_behind(ds: Dataset, sql: str) -> list[str] | None:
    """The first and last day a result is about, so a chart can mark a month that is not whole."""
    try:
        found = await periods.covered(ds, sql)
    except Exception as exc:  # the chart is worth showing without it
        logger.warning("Could not tell which days a chart on %s covers: %s", ds.id, exc)
        return None
    return [found.first.isoformat(), found.last.isoformat()] if found else None


async def _look_up_days(db: AsyncSession, q: Any, ds: Any) -> list[str] | None:
    """For SQL typed by hand and answers from before the days were kept. Once for each load."""
    key = (q.id, _iso(ds.last_refreshed))
    if key not in _days:
        if not q.generated_sql or ds.eda_status != "done" or _resting.get(ds.id, 0) > time.monotonic():
            return None
        dataset = await db.get(Dataset, ds.id)
        await db.commit()  # hand the connection back: a moving date is worked out by a query
        _days[key] = await _days_behind(dataset, q.generated_sql) if dataset else None
        while len(_days) > _DAYS_KEPT:
            _days.popitem(last=False)
    return _days[key]


def _shown(q: Any, loaded: datetime | None, until: str | None) -> dict[str, Any]:
    """The newest result we have for a chart, and the date of its data.

    `until` is how far the dataset goes now. An older result only knows when its data was loaded.
    """
    stored = dict(q.result_data or {})
    current = stored.pop("current", None) or {}
    config = q.chart_config
    if "rows" not in current:
        then = _data_time(q, loaded)
        return {
            "chart_config": config, "result_data": stored if "rows" in stored else None, "ai_insight": q.ai_insight,
            "as_of": until if loaded and then >= loaded else then.isoformat(),
            "covers": [q.covers["first"], q.covers["last"]] if q.covers else None,
        }
    if config and any(config.get(k) and config[k] not in current["columns"] for k in ("x_column", "y_column", "color_column")):
        config = {**config, "chart_type": "table"}
    same = (stored.get("columns"), stored.get("rows")) == (current["columns"], current["rows"])
    return {
        "chart_config": config,
        "result_data": {k: current[k] for k in ("columns", "rows", "truncated")},
        # The sentence was written about the old numbers.
        "ai_insight": q.ai_insight if same else None,
        "as_of": current["as_of"],
        "covers": current.get("covers"),
    }


async def _answers(db: AsyncSession, ids: Collection[uuid.UUID], workspace_id: uuid.UUID) -> list[Any]:
    rows = await db.execute(
        select(
            Query.id, Query.type, Query.input_text, Query.generated_sql, Query.chart_config, Query.result_data,
            Query.ai_insight, Query.created_at, Query.dataset_id,
            Query.evidence["data_loaded_at"].as_string().label("data_loaded_at"),
            Query.evidence["covers"].label("covers"),
        )
        .join(Dataset, Dataset.id == Query.dataset_id)
        .where(Dataset.workspace_id == workspace_id, Query.id.in_(ids))
    )
    return list(rows)


async def _charts(
    db: AsyncSession, layout: list[dict[str, Any]], workspace_id: uuid.UUID, *, public: bool
) -> dict[uuid.UUID, tuple[Any, dict[str, Any]]]:
    ids = _chart_ids(layout)
    if not ids:
        return {}
    answers = await _answers(db, ids, workspace_id)

    async def sources() -> dict[uuid.UUID, Any]:
        rows = await db.execute(
            select(Dataset.id, Dataset.last_refreshed, Dataset.eda_status)
            .where(Dataset.id.in_({q.dataset_id for q in answers}))
        )
        return {r.id: r for r in rows}

    loads = await sources()
    old = [q.id for q in answers if _needs_refresh(q, loads[q.dataset_id])]
    # Visitors do not queue: while one refresh runs, the rest see the last result and its date.
    if old and not (public and any(_is_refreshing(q.dataset_id) for q in answers if q.id in old)):
        await _refresh(db, old)
        redone = {q.id: q for q in await _answers(db, old, workspace_id)}
        answers = [redone.get(q.id, q) for q in answers]
        loads = await sources()
    until = await data_dates(db, loads, workspace_id)

    async def shown(q: Any) -> dict[str, Any]:
        ds = loads.get(q.dataset_id)
        loaded = _aware(ds.last_refreshed) if ds and ds.last_refreshed else None
        out = _shown(q, loaded, until.get(q.dataset_id))
        # The dataset only knows the days of its newest load, so an older result stays without them.
        if loaded and not out["covers"] and out["as_of"] == until.get(q.dataset_id):
            out["covers"] = await _look_up_days(db, q, ds)
        return out

    return {q.id: (q, await shown(q)) for q in answers}


# ── Figures ───────────────────────────────────────────────────────────


async def _figures(
    db: AsyncSession, layout: list[dict[str, Any]], workspace_id: uuid.UUID, *, with_sql: bool
) -> dict[str, dict[str, Any] | None]:
    """Current values for the figures that follow a measure, by widget id. None when there is nothing to show."""
    wanted = {str(w.get("id")): m for w in layout if (m := _measure_of(w))}
    if not wanted:
        return {}
    ids = {d for d, _ in wanted.values()}
    rows = await db.execute(
        select(Dataset.id, Dataset.pulse, Dataset.sensitive_columns, Dataset.schema_info)
        .where(Dataset.workspace_id == workspace_id, Dataset.id.in_(ids))
    )
    datasets = {r.id: r for r in rows}
    expressions = await _expressions(db, datasets)
    until = await data_dates(db, datasets, workspace_id)

    def figure(dataset_id: uuid.UUID, measure: str) -> dict[str, Any] | None:
        ds = datasets.get(dataset_id)
        pulse = (ds.pulse if ds else None) or {}
        m = next((m for m in pulse.get("metrics", []) if m["key"] == measure), None)
        # The pulse can be from before the column was marked private.
        if not ds or not m or _private_measure(
            measure, expressions.get((dataset_id, measure)), privacy.hidden_columns(ds)
        ):
            return None
        out = {
            "label": m["label"], "value": m["current"], "change_pct": m["change_pct"], "format": m["format"],
            "currency": m["currency"], "series": m["series"], "grain": pulse.get("grain"),
            "period": pulse.get("period"), "as_of": until.get(dataset_id),
        }
        # A pulse from before the query was kept has none until the next load.
        return out | {"sql": m.get("sql")} if with_sql else out

    return {widget_id: figure(*m) for widget_id, m in wanted.items()}


# ── The whole page ────────────────────────────────────────────────────


async def view(db: AsyncSession, d: Dashboard) -> dict[str, Any]:
    """Widgets and figures for people in the workspace."""
    return await _page(db, d, public=False)


async def public_view(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    """What a visitor sees, or None when the link does not work."""
    d = await db.scalar(select(Dashboard).where(Dashboard.public_slug == slug, is_open()))
    if not d:
        return None
    page = await _page(db, d, public=True)
    # Checked last: a reload can mark a column private, or bring one into a SELECT *.
    if await private_widgets(db, known_widgets(d.layout_json), d.workspace_id):
        close_link(d)
        await db.commit()
        return None
    return {
        "name": d.name, "created_at": d.created_at.isoformat(), "expires_at": _iso(d.share_expires_at), **page,
    }


async def _page(db: AsyncSession, d: Dashboard, *, public: bool) -> dict[str, Any]:
    # Only this workspace's answers are ever looked up, whatever a stored layout says.
    layout, workspace_id, with_sql = known_widgets(d.layout_json), d.workspace_id, bool(d.share_queries)
    charts = await _charts(db, layout, workspace_id, public=public)
    figures = await _figures(db, layout, workspace_id, with_sql=with_sql or not public)
    widgets: list[dict[str, Any]] = []
    for w in layout:
        if w["type"] != "chart":
            widgets.append(w)
            continue
        found = charts.get(_uuid(w.get("query_id")))  # type: ignore[arg-type]
        if not found:
            # Its dataset was deleted, or it never belonged here. The gap keeps the page in shape.
            widgets.append({**w, "missing": True})
            continue
        q, shown = found
        text: dict[str, Any] = {"input_text": q.input_text, "generated_sql": q.generated_sql}
        if public:
            # A chart made in the SQL editor has its SQL as the question.
            text = {"input_text": q.input_text if q.type != "sql" else None}
            text |= {"sql": q.generated_sql} if with_sql else {}
        widgets.append({**w, **text, **shown})
    dates = [w.get("as_of") for w in widgets] + [f["as_of"] for f in figures.values() if f]
    return {"widgets": widgets, "figures": figures, "as_of": _oldest(dates)}
