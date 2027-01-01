"""Dashboards: current numbers with their date, figures that follow a measure, and links that close."""
from __future__ import annotations

import asyncio
import uuid
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models import Dashboard, Dataset, Metric, Query, Workspace
from app.models.investigation import Investigation
from app.models.monitoring import Goal
from app.models.sharing import ShareLink
from app.services import dashboard_service, query_service, share_service
from tests.data.shop import START, WEEKS, shop_frame

TOTAL = "SELECT SUM(revenue) AS revenue FROM data"
BY_REGION = "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"
LAST_DAY = (START + timedelta(days=WEEKS * 7 + 1)).isoformat()


@pytest.fixture(autouse=True)
def rested():
    dashboard_service._resting.clear()
    dashboard_service._days.clear()


@pytest.fixture
async def chart(db, shop):
    """A question that was answered on the first load."""
    async def make(sql=TOTAL, **attrs):
        res = await query_service.run_untrusted_sql(shop, sql)
        q = Query(**{
            "dataset_id": shop.id, "user_id": shop.user_id, "type": "ai", "input_text": "What was revenue?",
            "generated_sql": sql, "result_data": {"columns": res.columns, "rows": res.rows},
            "chart_config": {"chart_type": "bar", "x_column": "region", "y_column": "revenue", "title": "Revenue"},
            "ai_insight": "Revenue was high.", "created_at": datetime.now(UTC),
            "evidence": {"data_loaded_at": shop.last_refreshed.isoformat()}, **attrs,
        })
        db.add(q)
        await db.commit()
        return q
    return make


@pytest.fixture
def board(client):
    """A dashboard holding these widgets."""
    async def make(*widgets, name="Shop"):
        made = (await client.post("/api/dashboards", json={"name": name})).json()["id"]
        res = await client.put(f"/api/dashboards/{made}", json={"layout_json": list(widgets)})
        assert res.status_code == 200, res.text
        return made
    return make


@pytest.fixture
def runs(monkeypatch):
    """Every time saved SQL is run."""
    seen = []
    real = query_service.run_untrusted_sql

    async def run(dataset, sql, **kwargs):
        seen.append(sql)
        await asyncio.sleep(0)
        return await real(dataset, sql, **kwargs)

    monkeypatch.setattr(query_service, "run_untrusted_sql", run)
    return seen


def widget(q, **more):
    return {"id": "c1", "type": "chart", "size": 6, "query_id": str(q.id), **more}


def figure(ds, measure="revenue", **more):
    return {"id": "f1", "type": "kpi_card", "size": 4, "config": {"dataset_id": str(ds.id), "measure": measure, **more}}


async def reload(load, shop, frame=None):
    """The next load of the same dataset, with half as much money in it."""
    return await load(frame if frame is not None else shop_frame().with_columns(pl.col("revenue") / 2), into=shop)


# ── Charts ────────────────────────────────────────────────────────────


async def test_a_chart_is_not_run_again_while_its_data_is_the_same(client, shop, chart, board, runs):
    d = await board(widget(await chart()))
    runs.clear()
    page = (await client.get(f"/api/dashboards/{d}")).json()
    assert runs == []
    w = page["widgets"][0]
    assert w["as_of"] == LAST_DAY == page["as_of"]
    assert w["ai_insight"] == "Revenue was high." and w["generated_sql"] == TOTAL


async def test_a_chart_follows_a_new_load_and_runs_once(client, db, load, shop, chart, board, runs):
    q = await chart()
    before = q.result_data["rows"][0][0]
    d = await board(widget(q))
    await reload(load, shop, shop_frame(extra_days=0).with_columns(pl.col("revenue") / 2))
    runs.clear()

    w = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    assert w["result_data"]["rows"][0][0] < before * 0.51
    assert set(w["result_data"]) == {"columns", "rows", "truncated"}
    assert w["as_of"] == (START + timedelta(days=WEEKS * 7 - 1)).isoformat()
    assert w["ai_insight"] is None  # it was written about the old number
    await client.get(f"/api/dashboards/{d}")
    assert runs == [TOTAL]

    await db.refresh(q)
    assert q.result_data["rows"][0][0] == before  # the receipt still describes this answer


async def test_the_sentence_stays_when_the_numbers_did_not_change(client, load, shop, chart, board):
    d = await board(widget(await chart()))
    await reload(load, shop, shop_frame())
    w = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    assert w["ai_insight"] == "Revenue was high."


async def test_sql_that_no_longer_runs_keeps_the_last_good_result(client, load, shop, chart, board, runs):
    q = await chart(BY_REGION)
    first_load = shop.last_refreshed
    d = await board(widget(q))
    await reload(load, shop, shop_frame().rename({"region": "area"}))
    runs.clear()
    for _ in range(3):
        w = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    assert runs == [BY_REGION]
    assert w["result_data"]["rows"] == q.result_data["rows"] and w["ai_insight"]
    # We know when that data was loaded, and not how far it went.
    assert datetime.fromisoformat(w["as_of"]) == first_load and "T" in w["as_of"]

    # At the next load it works again.
    await reload(load, shop)
    w = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    assert w["as_of"] == LAST_DAY and w["result_data"]["rows"] != q.result_data["rows"]


async def test_a_good_refresh_survives_a_bad_one(client, load, shop, chart, board):
    d = await board(widget(await chart(BY_REGION)))
    await reload(load, shop)
    good = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    await reload(load, shop, shop_frame(extra_days=9).rename({"region": "area"}))
    after = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]
    assert after["result_data"] == good["result_data"] and after["as_of"] == good["as_of"] == LAST_DAY


async def test_nothing_runs_while_the_data_is_being_analysed(client, db, load, shop, chart, board, runs):
    d = await board(widget(await chart()))
    await reload(load, shop)
    shop.eda_status = "running"
    await db.commit()
    runs.clear()
    assert (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]["result_data"]
    assert runs == []


@pytest.mark.parametrize("problem", [OSError("storage is down"), query_service.DataUnavailable("Try again.")])
async def test_data_that_cannot_be_loaded_is_not_tried_on_every_visit(
    client, load, shop, chart, board, monkeypatch, problem
):
    d = await board(widget(await chart()), {**widget(await chart(BY_REGION)), "id": "c2"})
    await reload(load, shop)
    tried = []

    async def down(dataset, sql, **_):
        tried.append(sql)
        raise problem

    monkeypatch.setattr(query_service, "run_untrusted_sql", down)
    for _ in range(3):
        assert (await client.get(f"/api/dashboards/{d}")).status_code == 200
    assert len(tried) == 1

    # It was the server's trouble and not the query's, so it is tried again later.
    monkeypatch.undo()
    dashboard_service._resting.clear()
    assert (await client.get(f"/api/dashboards/{d}")).json()["as_of"] == LAST_DAY


async def test_visitors_at_the_same_time_start_one_refresh(client, load, shop, chart, board, runs):
    d = await board(widget(await chart()))
    slug = (await client.post(f"/api/dashboards/{d}/share", json={"days": 7})).json()["public_slug"]
    await reload(load, shop)
    runs.clear()
    pages = [await client.get(f"/d/{slug}") for _ in range(3)]
    assert [p.status_code for p in pages] == [200] * 3
    assert runs == [TOTAL]

    # A visitor does not wait in line. They get the last result, with its date.
    await reload(load, shop, shop_frame())
    runs.clear()
    async with dashboard_service._refreshing.setdefault(shop.id, asyncio.Lock()):
        waiting = (await asyncio.wait_for(client.get(f"/d/{slug}"), 20)).json()
    assert waiting["widgets"][0]["result_data"] == pages[0].json()["widgets"][0]["result_data"]
    assert runs == []


async def test_a_slow_dataset_does_not_hold_up_the_others(client, load, shop, chart, board, db):
    other = await load(shop_frame(), name="Another shop")
    slow, quick = await chart(), await chart(dataset_id=other.id)
    boards = [await board(widget(q), name=str(q.id)) for q in (slow, quick)]
    await reload(load, shop)
    await reload(load, other)
    async with dashboard_service._refreshing.setdefault(shop.id, asyncio.Lock()):
        waiting = asyncio.create_task(client.get(f"/api/dashboards/{boards[0]}"))
        page = (await asyncio.wait_for(client.get(f"/api/dashboards/{boards[1]}"), 20)).json()
        assert page["widgets"][0]["result_data"]["rows"] != quick.result_data["rows"] and not waiting.done()
    assert (await waiting).json()["widgets"][0]["result_data"]["rows"] != slow.result_data["rows"]


async def test_a_busy_server_leaves_a_chart_for_the_next_view(client, load, shop, chart, board, monkeypatch):
    d = await board(widget(await chart()))
    await reload(load, shop)

    async def busy(*args, **kwargs):
        raise query_service.Busy("Other queries are still running.")

    with monkeypatch.context() as patch:
        patch.setattr(query_service, "run_untrusted_sql", busy)
        before = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]["result_data"]
    after = (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]["result_data"]
    assert before["rows"] and after["rows"] != before["rows"]


BY_MONTH = "SELECT DATE_TRUNC('month', order_date) AS month, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"


async def test_a_chart_says_which_days_it_covers(client, load, shop, chart, board, monkeypatch):
    """The last month of the shop is not finished. Without its last day the chart shows a collapse."""
    asked = []
    real = dashboard_service.periods.covered

    async def covered(dataset, sql):
        asked.append(sql)
        return await real(dataset, sql)

    monkeypatch.setattr(dashboard_service.periods, "covered", covered)
    typed = await chart(BY_MONTH)
    told = await chart(BY_MONTH, evidence={
        "data_loaded_at": shop.last_refreshed.isoformat(),
        "covers": {"first": "2026-02-10", "last": "2026-03-31", "chosen": True},
    })
    undated = await chart(TOTAL)
    d = await board(widget(typed), widget(told, id="c2"), widget(undated, id="c3"), {"id": "n", "type": "text", "size": 3})

    async def days() -> list:
        return [w["covers"] for w in (await client.get(f"/api/dashboards/{d}")).json()["widgets"] if w["type"] == "chart"]

    first = START.isoformat()
    assert await days() == [[first, LAST_DAY], ["2026-02-10", "2026-03-31"], None]
    await days()
    assert sorted(asked) == sorted([BY_MONTH, TOTAL])  # worked out once

    # A newer load goes further, and the answer that kept its days gets new ones with its new numbers.
    await load(shop_frame(extra_days=5).with_columns(pl.col("revenue") / 2), into=shop)
    longer = (START + timedelta(days=WEEKS * 7 + 4)).isoformat()
    assert await days() == [[first, longer], [first, longer], None]


async def test_an_older_result_does_not_borrow_the_days_of_a_newer_load(client, load, shop, chart, board):
    d = await board(widget(await chart(BY_MONTH)))
    await load(shop_frame(extra_days=5).rename({"revenue": "sales"}), into=shop)  # so the SQL no longer runs
    assert (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]["covers"] is None


async def test_a_deleted_chart_leaves_a_gap(client, db, shop, chart, board):
    q = await chart()
    d = await board(widget(q))
    await db.delete(q)
    await db.commit()
    assert (await client.get(f"/api/dashboards/{d}")).json()["widgets"][0]["missing"] is True
    # The rest can still be edited.
    note = {"id": "n", "type": "text", "size": 6, "config": {"title": "", "body": "Hello"}}
    assert (await client.put(f"/api/dashboards/{d}", json={"layout_json": [widget(q), note]})).status_code == 200


# ── Figures ───────────────────────────────────────────────────────────


async def test_a_figure_follows_its_measure(client, load, shop, board):
    d = await board(figure(shop, view="trend"))
    page = (await client.get(f"/api/dashboards/{d}")).json()
    found, pulse = page["figures"]["f1"], shop.pulse
    revenue = next(m for m in pulse["metrics"] if m["key"] == "revenue")
    assert found["value"] == revenue["current"] and found["change_pct"] == revenue["change_pct"]
    assert found["label"] == "Revenue" and found["format"] == "currency"
    assert found["period"] == pulse["period"] and found["grain"] == "week" and len(found["series"]) > 5
    assert found["as_of"] == LAST_DAY
    assert page["widgets"][0]["config"]["view"] == "trend"

    await reload(load, shop)
    assert (await client.get(f"/api/dashboards/{d}")).json()["figures"]["f1"]["value"] == found["value"] / 2


async def with_queries(db, shop):
    """Each measure with the query behind it, as a load keeps it."""
    shop.pulse = {**shop.pulse, "metrics": [{**m, "sql": f"SELECT SUM({m['key']}) FROM data"} for m in shop.pulse["metrics"]]}
    await db.commit()


async def test_a_figure_has_its_query(client, db, shop, board):
    shop.pulse = {**shop.pulse, "metrics": [{k: v for k, v in m.items() if k != "sql"} for m in shop.pulse["metrics"]]}
    await db.commit()
    d = await board(figure(shop))

    async def sql():
        return (await client.get(f"/api/dashboards/{d}")).json()["figures"]["f1"]["sql"]

    assert await sql() is None  # loaded before queries were kept
    await with_queries(db, shop)
    assert await sql() == "SELECT SUM(revenue) FROM data"


async def test_figures_that_cannot_be_shown_are_empty(client, db, shop, board):
    d = await board(figure(shop), {**figure(shop, "no_such_measure"), "id": "f2"}, {**figure(shop, "aov"), "id": "f3"})
    db.add(Metric(dataset_id=shop.id, kind="measure", name="aov", expression="SUM(quantity) / COUNT(*)"))
    shop.pulse = {**shop.pulse, "metrics": [*shop.pulse["metrics"], {**shop.pulse["metrics"][0], "key": "aov"}]}
    await db.commit()
    figures = (await client.get(f"/api/dashboards/{d}")).json()["figures"]
    assert figures["f1"] and figures["f3"] and figures["f2"] is None

    # Private now, while the stored pulse is from before.
    for column, gone in (("revenue", "f1"), ("quantity", "f3")):
        shop.sensitive_columns = {column: {"kind": "other", "source": "person", "hidden": True}}
        await db.commit()
        assert (await client.get(f"/api/dashboards/{d}")).json()["figures"][gone] is None

    for metric in await db.scalars(select(Metric)):
        await db.delete(metric)
    await db.delete(await db.get(Dataset, shop.id))
    await db.commit()
    assert set((await client.get(f"/api/dashboards/{d}")).json()["figures"].values()) == {None}


async def test_a_typed_number_from_an_older_dashboard_still_shows(client, board):
    typed = {"id": "k", "type": "kpi_card", "size": 4, "config": {"label": "Target", "value": "1200", "unit": "£"}}
    d = await board(typed)
    page = (await client.get(f"/api/dashboards/{d}")).json()
    assert page["widgets"] == [typed] and page["figures"] == {} and page["as_of"] is None


async def test_data_without_dates_says_when_it_was_loaded(client, db, shop, chart, board):
    d = await board(widget(await chart()))
    shop.pulse = {"metrics": [], "reason": "no_dates"}
    await db.commit()
    as_of = (await client.get(f"/api/dashboards/{d}")).json()["as_of"]
    assert datetime.fromisoformat(as_of) == shop.last_refreshed and "T" in as_of


# ── Saving ────────────────────────────────────────────────────────────


@pytest.fixture
async def stranger(db, shop):
    """The same kind of dataset and answer, in someone else's workspace."""
    from app.services.auth_service import create_user

    user = await create_user(db, name="Other", email="other@example.com", password="testpassword123", provider="email")
    workspace = await db.scalar(select(Workspace).where(Workspace.owner_id == user.id))
    ds = Dataset(workspace_id=workspace.id, user_id=user.id, name="Theirs", source_type="csv", eda_status="done",
                 pulse=shop.pulse, last_refreshed=shop.last_refreshed)
    db.add(ds)
    await db.commit()
    q = Query(dataset_id=ds.id, user_id=user.id, type="ai", input_text="Secret", generated_sql="SELECT 1",
              result_data={"columns": ["secret"], "rows": [[1]]})
    db.add(q)
    await db.commit()
    return ds, q


@pytest.mark.parametrize("bad", [
    {"type": "chart", "query_id": "not-a-uuid"},
    {"type": "chart"},
    {"type": "filter", "config": {}},
    {"type": "kpi_card", "config": {"dataset_id": "x", "measure": "revenue"}},
    {"type": "kpi_card", "config": {"dataset_id": "0b5c2c52-0b53-4a0e-9a39-2f9c1f6f3a10"}},
    {"type": "kpi_card", "config": {"dataset_id": "0b5c2c52-0b53-4a0e-9a39-2f9c1f6f3a10", "measure": "revenue"}},
    {"type": "chart", "query_id": "0b5c2c52-0b53-4a0e-9a39-2f9c1f6f3a10"},
    {"type": "text", "config": {"body": "x" * 20_000}},
    {"type": "text", "config": {"title": "x" * 201}},
    "chart",
], ids=lambda bad: str(bad)[:60])
async def test_a_layout_that_makes_no_sense_is_refused(client, board, bad):
    d = await board()
    res = await client.put(f"/api/dashboards/{d}", json={"layout_json": [bad]})
    assert res.status_code == 400 and res.json()["detail"].endswith(".")
    assert (await client.get(f"/api/dashboards/{d}")).json()["widgets"] == []


async def test_other_workspaces_stay_out(client, db, board, stranger):
    ds, q = stranger
    d = await board()
    for w in (widget(q), figure(ds)):
        res = await client.put(f"/api/dashboards/{d}", json={"layout_json": [w]})
        assert res.status_code == 400 and "Secret" not in res.text and "Theirs" not in res.text
    # Even if a stored layout names them, nothing of theirs is read.
    row = await db.get(Dashboard, uuid.UUID(d))
    row.layout_json = [widget(q), figure(ds)]
    await db.commit()
    page = (await client.get(f"/api/dashboards/{d}")).json()
    assert page["widgets"][0]["missing"] is True and page["figures"] == {"f1": None}
    assert (await client.get("/api/dashboards")).json()[0]["as_of"] is None


async def test_old_layouts_open_without_their_dead_widgets(client, db, board):
    d = await board()
    row = await db.get(Dashboard, uuid.UUID(d))
    row.layout_json = [{"type": "filter", "config": {}}, {"type": "chart", "query_id": "broken"}, None]
    await db.commit()
    page = (await client.get(f"/api/dashboards/{d}")).json()
    assert [w["type"] for w in page["widgets"]] == ["chart"] and page["widgets"][0]["missing"] is True
    assert (await client.post(f"/api/dashboards/{d}/share", json={})).status_code == 200


async def test_widgets_get_an_id_and_a_size(client, board):
    note = {"type": "text", "config": {"title": "A\x00B", "body": "x"}}
    d = await board({**note, "id": "same", "size": 5}, {**note, "id": "same"}, note)
    widgets = (await client.get(f"/api/dashboards/{d}")).json()["widgets"]
    assert len({w["id"] for w in widgets}) == 3 and {w["size"] for w in widgets} == {6}
    assert widgets[0]["config"]["title"] == "AB"


async def test_a_name_has_to_be_one(client, board):
    d = await board()
    for name in ("", "   ", "x" * 300):
        assert (await client.put(f"/api/dashboards/{d}", json={"name": name})).status_code == 422
        assert (await client.post("/api/dashboards", json={"name": name})).status_code == 422


# ── Adding an answer from the page it was asked on ────────────────────


async def add(client, d, q):
    return await client.post(f"/api/dashboards/{d}/charts", json={"query_id": str(q.id)})


async def test_an_answer_goes_at_the_end_once(client, chart, board):
    first, second = await chart(), await chart(BY_REGION)
    note = {"id": "n", "type": "text", "size": 3, "config": {"title": "Read me", "body": "x"}}
    d = await board(widget(first, config={"title": "Money"}), note)
    res = await add(client, d, second)
    assert res.status_code == 200 and res.json() == {"id": d, "name": "Shop"}

    before = (await client.get(f"/api/dashboards/{d}")).json()
    *old, last = before["layout_json"]
    assert old == [widget(first, config={"title": "Money"}), note]
    assert last == {"id": last["id"], "type": "chart", "size": 6, "query_id": str(second.id)}  # as add-dialog.tsx adds it
    assert last["id"] not in ("c1", "n") and before["widgets"][-1]["result_data"]["rows"]

    for q in (first, second):
        assert (await add(client, d, q)).json() == {"id": d, "name": "Shop"}
    after = (await client.get(f"/api/dashboards/{d}")).json()
    assert after["layout_json"] == before["layout_json"] and after["version"] == before["version"]


async def test_adding_to_what_is_not_yours_is_refused(client, db, chart, board, stranger):
    _, theirs = stranger
    q, d = await chart(), await board()
    elsewhere = Dashboard(workspace_id=(await db.get(Dataset, theirs.dataset_id)).workspace_id,
                          user_id=theirs.user_id, name="Theirs", layout_json=[])
    db.add(elsewhere)
    await db.commit()
    for board_id, answer in ((d, theirs), (elsewhere.id, q), (uuid.uuid4(), q)):
        res = await add(client, board_id, answer)
        assert res.status_code == 404 and "Theirs" not in res.text and "Secret" not in res.text
    assert (await client.post(f"/api/dashboards/{d}/charts", json={"query_id": str(uuid.uuid4())})).status_code == 404
    assert (await client.post(f"/api/dashboards/{d}/charts", json={"query_id": "x"})).status_code == 422
    empty = await chart(generated_sql=None, result_data=None)
    res = await add(client, d, empty)
    assert res.status_code == 400 and "no query" in res.json()["detail"]
    assert (await client.get(f"/api/dashboards/{d}")).json()["layout_json"] == []


async def test_a_full_dashboard_takes_no_more(client, chart, board):
    note = {"type": "text", "size": 3, "config": {"title": "x"}}
    q = await chart()
    d = await board(widget(q), *[note] * (dashboard_service.MAX_WIDGETS - 1))
    res = await add(client, d, await chart(BY_REGION))
    assert res.status_code == 400 and "up to 60" in res.json()["detail"]
    assert (await add(client, d, q)).status_code == 200  # it is on there already


async def test_a_private_answer_does_not_get_onto_a_public_dashboard(client, db, shop, chart, board):
    private, fine, d, closed = await chart(BY_REGION), await chart(), await board(), await board()
    await client.post(f"/api/dashboards/{d}/share", json={})
    shop.sensitive_columns = {"region": {"kind": "other", "source": "person", "hidden": True}}
    await db.commit()
    res = await add(client, d, private)
    assert res.status_code == 409 and "stop sharing" in res.json()["detail"]
    assert (await add(client, d, fine)).status_code == 200 == (await add(client, closed, private)).status_code
    assert len((await client.get(f"/api/dashboards/{d}")).json()["layout_json"]) == 1


async def test_two_added_at_once_are_both_kept(client, chart, board, monkeypatch):
    """SQLite has no row locks. Here the one that comes second waits for the first, as in Postgres."""
    first, second, d = await chart(), await chart(BY_REGION), await board()
    real, waited = AsyncSession.get, []

    async def get(self, entity, ident, **options):
        if options.get("with_for_update") and not waited:
            waited.append(ident)
            assert (await add(client, d, first)).status_code == 200
        return await real(self, entity, ident, **options)

    monkeypatch.setattr(AsyncSession, "get", get)
    assert (await add(client, d, second)).status_code == 200 and waited
    layout = (await client.get(f"/api/dashboards/{d}")).json()["layout_json"]
    assert [w["query_id"] for w in layout] == [str(first.id), str(second.id)]


# ── The list ──────────────────────────────────────────────────────────


async def test_the_list_says_what_is_on_each_and_how_old_it_is(client, shop, chart, board):
    note = {"id": "n", "type": "text", "size": 6, "config": {"title": "Read me", "body": "x"}}
    untitled = await chart(chart_config=None)
    await board(note, widget(await chart()), figure(shop, label="Money in"), {**widget(untitled), "id": "c2"})
    await board({**note, "config": {"title": "", "body": "x"}}, name="Notes")
    typed = widget(await chart(BY_REGION, type="sql", input_text=BY_REGION, chart_config=None))
    await board(typed, {**typed, "id": "c2", "size": 3, "config": {"title": "By region"}}, name="Queries")
    items = {i["name"]: i for i in (await client.get("/api/dashboards")).json()}
    assert items["Shop"]["shows"] == ["Read me", "Revenue", "Money in", "What was revenue?"]
    assert items["Shop"]["as_of"] == LAST_DAY
    assert items["Notes"]["shows"] == [] and items["Notes"]["as_of"] is None
    assert items["Queries"]["shows"] == ["A query", "By region"]
    assert [w["size"] for w in items["Queries"]["layout_json"]] == [6, 3]
    assert items["Notes"]["share_expires_at"] is None and items["Notes"]["share_queries"] is False


# ── What was built on a dataset ───────────────────────────────────────


async def test_a_dataset_lists_what_was_built_on_it(client, db, load, shop, chart, board, stranger):
    url = f"/api/sources/{shop.id}/uses"
    assert (await client.get(url)).json() == {"investigations": [], "goals": [], "dashboards": []}

    other = await load(shop_frame().head(600), name="Another")
    by = {"workspace_id": shop.workspace_id, "user_id": shop.user_id, "params": {}}
    old = datetime.now(UTC) - timedelta(days=9)
    done = [Investigation(**by, dataset_id=shop.id, title=f"Finding {n}", status="done", created_at=old + timedelta(days=n))
            for n in range(7)]
    db.add_all([
        *done, Investigation(**by, dataset_id=shop.id, title="Running", status="running"),
        Investigation(**by, dataset_id=other.id, title="Elsewhere", status="done"),
    ])
    about = {"workspace_id": shop.workspace_id, "user_id": shop.user_id, "grain": "month"}
    known = {"metric_label": "Revenue", "format": "currency", "currency": "£", "days": []}
    db.add_all([
        Goal(**about, dataset_id=shop.id, metric="revenue", target=80_000, progress=known, created_at=old),
        Goal(**about, dataset_id=shop.id, metric="units_returned", target=12.5, direction="at_most",
             progress={"status": "broken", "note": "Gone."}),
        Goal(**about, dataset_id=other.id, metric="revenue", target=1, progress=known),
    ])
    await db.commit()
    by_answer = await board(widget(await chart()), name="Charts")
    by_measure = await board({"id": "n", "type": "text", "size": 3}, figure(shop), name="Figures")
    await board(figure(other), widget(await chart(dataset_id=other.id), id="c2"), name="Not this one")

    found = (await client.get(url)).json()
    assert [i["title"] for i in found["investigations"]] == [f"Finding {n}" for n in (6, 5, 4, 3, 2)]
    assert found["investigations"][0]["id"] == str(done[6].id)
    assert [g["label"] for g in found["goals"]] == [
        "Revenue, at least £80,000 per month", "Units returned, at most 12.50 per month",
    ]
    assert {d["id"]: d["name"] for d in found["dashboards"]} == {by_answer: "Charts", by_measure: "Figures"}

    theirs, _ = stranger
    assert (await client.get(f"/api/sources/{theirs.id}/uses")).status_code == 404


# ── Sharing ───────────────────────────────────────────────────────────


async def test_sharing_again_makes_a_new_address(client, chart, board):
    d = await board(widget(await chart()))
    first = (await client.post(f"/api/dashboards/{d}/share", json={"days": 30})).json()
    assert first["is_public"] and first["share_expires_at"]
    assert (await client.get(f"/d/{first['public_slug']}")).status_code == 200
    second = (await client.post(f"/api/dashboards/{d}/share", json={"days": None, "include_queries": True})).json()
    assert second["public_slug"] != first["public_slug"] and second["share_expires_at"] is None and second["share_queries"]
    assert (await client.get(f"/d/{first['public_slug']}")).status_code == 404

    closed = (await client.delete(f"/api/dashboards/{d}/share")).json()
    assert closed["is_public"] is False and closed["public_slug"] is None
    assert (await client.get(f"/d/{second['public_slug']}")).status_code == 404
    third = (await client.post(f"/api/dashboards/{d}/share", json={})).json()
    assert third["public_slug"] not in (first["public_slug"], second["public_slug"])
    assert (await client.post(f"/api/dashboards/{d}/share", json={"days": 12})).status_code == 422


async def test_a_link_expires(client, db, chart, board):
    d = await board(widget(await chart()))
    slug = (await client.post(f"/api/dashboards/{d}/share", json={"days": 7})).json()["public_slug"]
    assert (await client.get(f"/d/{slug}")).json()["expires_at"]
    row = await db.get(Dashboard, uuid.UUID(d), populate_existing=True)
    row.share_expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()
    assert (await client.get(f"/d/{slug}")).status_code == 404
    assert (await client.get(f"/api/dashboards/{d}")).json()["is_public"] is False


async def test_visitors_see_the_queries_only_when_asked(client, db, shop, chart, board):
    await with_queries(db, shop)
    typed_sql = await chart(BY_REGION, type="sql", input_text=BY_REGION)
    d = await board(widget(await chart()), {**widget(typed_sql), "id": "c2"}, figure(shop))
    slug = (await client.post(f"/api/dashboards/{d}/share", json={})).json()["public_slug"]
    res = await client.get(f"/d/{slug}")
    assert "SELECT" not in res.text
    page = res.json()
    assert page["figures"]["f1"]["value"] and page["as_of"] == LAST_DAY and "sql" not in page["figures"]["f1"]
    assert page["widgets"][0]["input_text"] == "What was revenue?" and page["widgets"][1]["input_text"] is None
    slug = (await client.post(f"/api/dashboards/{d}/share", json={"include_queries": True})).json()["public_slug"]
    page = (await client.get(f"/d/{slug}")).json()
    assert [w.get("sql") for w in page["widgets"]] == [TOTAL, BY_REGION, None]
    assert page["figures"]["f1"]["sql"] == "SELECT SUM(revenue) FROM data"


async def test_private_columns_and_measures_cannot_be_shared(client, db, shop, chart, board):
    q = await chart(BY_REGION)
    charts, figures, empty = await board(widget(q)), await board(figure(shop)), await board()
    await client.post(f"/api/dashboards/{empty}/share", json={})
    shop.sensitive_columns = {
        c: {"kind": "other", "source": "person", "hidden": True} for c in ("region", "revenue")
    }
    await db.commit()
    for d in (charts, figures):
        res = await client.post(f"/api/dashboards/{d}/share", json={})
        assert res.status_code == 409 and "private column" in res.json()["detail"]
    for w in (widget(q), figure(shop)):
        res = await client.put(f"/api/dashboards/{empty}", json={"layout_json": [w]})
        assert res.status_code == 409 and "stop sharing" in res.json()["detail"]


async def _slugs(client, *boards):
    return [(await client.post(f"/api/dashboards/{d}/share", json={})).json()["public_slug"] for d in boards]


async def test_marking_a_column_private_closes_what_shows_it(client, db, shop, chart, board):
    boards = [
        await board(widget(await chart(BY_REGION))),
        await board(widget(await chart("SELECT * FROM data LIMIT 3"))),
        await board(figure(shop, "revenue")),
        await board(widget(await chart("SELECT COUNT(DISTINCT region) AS regions FROM data"))),  # a count is fine
        await board(figure(shop, "quantity")),
    ]
    slugs = await _slugs(client, *boards)
    rows = [
        Investigation(
            workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title=t, status="done",
            result={"evidence": [{"id": "E1", "sql": sql, "columns": ["x"], "rows": []}]}, params={},
        ) for t, sql in (("a", BY_REGION), ("b", "SELECT COUNT(*) AS x FROM data"))
    ]
    db.add_all(rows)
    await db.commit()
    links = [await share_service.share(db, r, shop.user_id, days=None, include_receipts=True) for r in rows]
    await db.commit()

    assert await share_service.close_links_showing(db, shop, set()) == 0
    assert await share_service.close_links_showing(db, shop, {"region", "revenue"}) == 4
    await db.commit()
    assert [(await client.get(f"/d/{s}")).status_code for s in slugs] == [404, 404, 404, 200, 200]
    assert [(await client.get(f"/s/{x.slug}")).status_code for x in links] == [404, 200]
    assert await share_service.close_links_showing(db, shop, {"region", "revenue"}) == 0


async def test_a_private_column_that_arrives_later_closes_the_link(client, db, shop, chart, board):
    everything = await board(widget(await chart("SELECT * FROM data LIMIT 3")))
    slug, = await _slugs(client, everything)
    assert (await client.get(f"/d/{slug}")).status_code == 200
    # Nobody pressed a button: say a reload marked it.
    shop.sensitive_columns = {"region": {"kind": "name", "source": "detected", "hidden": True}}
    await db.commit()
    res = await client.get(f"/d/{slug}")
    assert res.status_code == 404 and "West" not in res.text
    assert (await client.get(f"/api/dashboards/{everything}")).json()["is_public"] is False


async def test_a_reload_that_brings_a_private_column_shows_it_to_no_visitor(client, db, load, shop, chart, board):
    everything = await board(widget(await chart("SELECT * FROM data LIMIT 3")))
    slug, = await _slugs(client, everything)
    people = pl.Series("email", [f"person{i}@example.com" for i in range(len(shop_frame()))])
    db.autoflush = False  # as on the server, where a load is only written when it is complete
    await reload(load, shop, shop_frame().with_columns(people))
    res = await client.get(f"/d/{slug}")
    assert res.status_code == 404 and "example.com" not in res.text


async def test_a_shared_investigation_is_checked_again_when_it_is_read(client, db, shop):
    row = Investigation(
        workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="a", status="done", params={},
        result={"evidence": [{"id": "E1", "sql": BY_REGION, "columns": ["x"], "rows": []}]},
    )
    db.add(row)
    await db.commit()
    link = await share_service.share(db, row, shop.user_id, days=None, include_receipts=True)
    await db.commit()
    assert (await client.get(f"/s/{link.slug}")).status_code == 200
    shop.sensitive_columns = {"region": {"kind": "other", "source": "person", "hidden": True}}
    await db.commit()
    assert (await client.get(f"/s/{link.slug}")).status_code == 404
    assert (await db.scalar(select(ShareLink.views).where(ShareLink.id == link.id))) == 1


async def test_the_public_page_is_rate_limited(anon_client):
    from app.middleware.rate_limit import limiter

    limiter.reset()
    codes = [(await anon_client.get("/d/nothing-here")).status_code for _ in range(61)]
    limiter.reset()
    assert codes[:60] == [404] * 60 and codes[60] == 429


async def test_a_shared_investigation_says_when_its_data_was_loaded(client, db, shop):
    def at(minutes: int) -> str:
        return (shop.last_refreshed.replace(tzinfo=UTC) + timedelta(minutes=minutes)).isoformat()

    async def seen(steps) -> str | None:
        row = Investigation(
            workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="a", status="done",
            params={}, result={"evidence": []}, steps=steps,
        )
        db.add(row)
        await db.commit()
        link = await share_service.share(db, row, shop.user_id, days=None, include_receipts=True)
        await db.commit()
        return (await client.get(f"/s/{link.slug}")).json()["data_loaded_at"]

    assert await seen([{"at": at(1)}, {"at": at(2)}]) == at(0)
    assert await seen([{"at": at(-1)}, {"at": at(1)}]) is None  # loaded again while it ran
    assert await seen([]) is None


# ── Two people at once ────────────────────────────────────────────────


async def test_an_older_copy_does_not_overwrite_a_newer_one(client, board):
    note = {"id": "n1", "type": "text", "size": 6, "config": {"body": "Mine"}}
    d = await board(note)
    ann = (await client.get(f"/api/dashboards/{d}")).json()["version"]
    assert ann == next(b["version"] for b in (await client.get("/api/dashboards")).json() if b["id"] == d)
    body = {"layout_json": [note, {**note, "id": "n2"}], "version": ann}
    saved = await client.put(f"/api/dashboards/{d}", json=body)
    assert saved.status_code == 200 and saved.json()["version"] != ann

    ben = await client.put(f"/api/dashboards/{d}", json={"layout_json": [], "version": ann})
    assert ben.status_code == 409 and "Someone else" in ben.json()["detail"]
    page = (await client.get(f"/api/dashboards/{d}")).json()
    assert [w["id"] for w in page["widgets"]] == ["n1", "n2"]

    await client.post(f"/api/dashboards/{d}/share", json={"days": 7})  # sharing is not a change to the page
    again = await client.put(f"/api/dashboards/{d}", json={"name": "Later", "version": page["version"]})
    assert again.status_code == 200
    assert (await client.put(f"/api/dashboards/{d}", json={"layout_json": []})).status_code == 200  # an older site
