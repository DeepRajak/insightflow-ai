"""Questions over the API: staged answers, the person's own list, usage, and SQL that must not get through."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from sqlalchemy import func, select, update

from app.config import settings
from app.models.query import Query
from app.services import dashboard_service, query_service, stored_answers
from app.services.ai import budget
from app.services.ai.service import finish_wording, run_ai_query
from tests.data.shop import shop_frame
from tests.test_api.test_team import person  # noqa: F401
from tests.test_services.test_answers import RICH, plan

MERGE = "WITH x AS (SELECT 1 AS a) MERGE INTO data USING x ON true WHEN MATCHED THEN DELETE"


async def test_a_staged_answer_belongs_to_whoever_asked(client, shop, fake_ai, person):  # noqa: F811
    fake_ai.replies = [plan(RICH), "Four regions sold similar amounts."]
    question = {"dataset_id": str(shop.id), "question": "Revenue by region?", "staged": True}
    first = (await client.post("/api/queries/ai", json=question)).json()
    assert first["evidence"]["wording"] == "pending" and first["result_data"]["rows"]
    url = f"/api/queries/{first['query_id']}/wording"
    sam = await person("Sam", "viewer")
    assert (await sam("POST", url)).status_code == 403
    assert (await (await person("Kim"))("POST", url)).status_code == 404  # another workspace
    final = (await client.post(url)).json()
    assert final["insight"] == "Four regions sold similar amounts." and "wording" not in final["evidence"]
    assert (await client.post(url)).json() == final
    assert len(fake_ai.requests) == 2


async def test_my_questions_come_back_with_their_answers(client, shop, fake_ai, db, person):  # noqa: F811
    fake_ai.replies = [plan(), plan('SELECT "order_id", "revenue" FROM data LIMIT 300')]
    for question in ("Revenue by region?", "List the orders"):
        await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": question})
    # SQLite stores whole seconds, so the first is moved back to have an order.
    earlier = datetime.now(UTC) - timedelta(minutes=1)
    await db.execute(update(Query).where(Query.input_text == "Revenue by region?").values(created_at=earlier))
    await db.commit()
    url = f"/api/queries/mine?dataset_id={shop.id}"
    short, long = (await client.get(url)).json()
    assert short["question"] == "Revenue by region?" and short["insight"] and short["asked_at"]
    assert set(short["result_data"]) == {"columns", "rows", "truncated"} and len(short["result_data"]["rows"]) == 4
    assert long["result_data"] == {"columns": [], "rows": [], "left_out": True}
    # A dashboard keeps its newer result beside the one that was answered from.
    q = await db.get(Query, uuid.UUID(short["query_id"]))
    q.result_data = {**q.result_data, "current": {"rows": [["newer", 1]]}}
    await db.commit()
    assert "newer" not in (await client.get(url)).text
    sam = await person("Sam", "viewer")
    assert (await sam("GET", url)).json() == []


async def test_usage(client, shop, fake_ai):
    before = (await client.get("/api/queries/usage")).json()
    fake_ai.replies = [plan()]
    await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "Revenue by region?"})
    after = (await client.get("/api/queries/usage")).json()
    assert after["used"] == before["used"] + 1 and after["limit"] == settings.UNCONFIRMED_DAILY_AI_CEILING
    assert datetime.fromisoformat(after["resets_at"]) == budget.resets_at()


async def test_rows_that_cannot_be_loaded_are_a_503(client, shop, fake_ai, monkeypatch):
    async def gone(*args, **kwargs):
        raise query_service.DataUnavailable("The file behind this dataset cannot be read.")

    monkeypatch.setattr(query_service, "get_or_load_duckdb", gone)
    fake_ai.replies = [plan()]
    res = await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "Revenue?"})
    assert (res.status_code, res.json()["detail"]) == (503, "The file behind this dataset cannot be read.")
    res = await client.post(f"/api/sources/{shop.id}/metrics", json={"kind": "measure", "name": "x", "expression": "COUNT(*)"})
    assert res.status_code == 503  # and not "that expression does not work"


async def _orders(ds) -> int:
    return (await query_service.run_sql(ds, "SELECT COUNT(*) FROM data")).rows[0][0]


async def test_merge_is_refused_on_every_path(client, shop, fake_ai, db, test_user):
    """DuckDB runs MERGE behind a WITH as one statement, and everyone shares the table."""
    from app.services.mcp_tools import TOOLS, ToolError

    before = await _orders(shop)
    res = await client.post("/api/queries/sql", json={"dataset_id": str(shop.id), "sql": MERGE})
    assert res.status_code == 400 and "MERGE" in res.json()["detail"]

    from app.models import Workspace

    workspace = await db.get(Workspace, shop.workspace_id)
    with pytest.raises(ToolError, match="MERGE"):
        await TOOLS["run_sql"].run(db, test_user, workspace, {"dataset_id": str(shop.id), "sql": MERGE})

    fake_ai.replies = [plan(MERGE)] * 3  # written by the model
    res = await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "Tidy up?"})
    assert res.status_code == 422

    saved = Query(  # saved for a chart, and run again after the next load
        dataset_id=shop.id, user_id=test_user.id, type="ai", input_text="x", generated_sql=MERGE,
        chart_config={"chart_type": "bar"}, result_data={"columns": ["a"], "rows": [[1]]},
        created_at=datetime.now(UTC) - timedelta(days=1),
    )
    db.add(saved)
    await db.commit()
    await dashboard_service._refresh(db, [saved.id])
    await db.refresh(saved)
    assert "rows" not in saved.result_data["current"] and saved.result_data["rows"] == [[1]]
    assert await _orders(shop) == before


async def test_an_error_shows_the_place_but_no_private_value(client, load):
    people = [f"{n}@mail.test" for n in ("ada", "bo", "cy", "di")]
    frame = shop_frame()
    ds = await load(frame.with_columns(pl.Series("customer_email", [people[i % 4] for i in range(frame.height)])))

    async def detail(sql):
        res = await client.post("/api/queries/sql", json={"dataset_id": str(ds.id), "sql": sql})
        assert res.status_code == 400
        return res.json()["detail"]

    text = await detail("SELECT CAST(customer_email AS INTEGER) AS n FROM data")
    assert "mail.test" not in text and "Conversion Error" in text and "LINE 1:" in text and "^" in text
    assert "nope" in await detail("SELECT nope FROM data")


async def test_our_database_keeps_only_the_start_of_a_large_result(db, test_user, shop, fake_ai, monkeypatch):
    monkeypatch.setattr(query_service, "MAX_STORED_BYTES", 500)
    fake_ai.replies = [plan("SELECT order_id, region, product FROM data")]
    await run_ai_query(db=db, user=test_user, dataset=shop, question="List the orders", conversation_history=[])
    q = await db.scalar(select(Query).where(Query.dataset_id == shop.id))
    assert 0 < len(q.result_data["rows"]) < 50 and q.result_data["truncated"]
    q.created_at = datetime.now(UTC) - timedelta(days=1)
    await db.commit()
    await dashboard_service._refresh(db, [q.id])
    await db.refresh(q)
    assert 0 < len(q.result_data["current"]["rows"]) < 50 and q.result_data["current"]["truncated"]


async def test_history_does_not_load_results(client, shop, db, test_user, test_engine):
    from sqlalchemy import event

    q = Query(
        dataset_id=shop.id, user_id=test_user.id, type="ai", input_text="Total?", generated_sql="SELECT 1",
        chart_config={}, result_data={"columns": ["a"], "rows": [[1]]},
    )
    db.add(q)
    await db.commit()
    seen = []
    event.listen(test_engine.sync_engine, "before_cursor_execute", lambda *a: seen.append(a[2]))
    assert len((await client.get(f"/api/queries?dataset_id={shop.id}")).json()) == 1
    assert (await client.post(f"/api/queries/{q.id}/verify")).json()["is_verified"]
    assert not [s for s in seen if "result_data" in s]


async def test_a_definition_cannot_take_a_name_that_is_used(client, shop):
    url = f"/api/sources/{shop.id}/metrics"
    one, two = [
        (await client.post(url, json={"kind": "measure", "name": n, "expression": "COUNT(*)"})).json() for n in ("one", "two")
    ]
    res = await client.put(f"/api/metrics/{two['id']}", json={"name": "one"})
    assert res.status_code == 409 and "already a definition called one" in res.json()["detail"]
    assert {one["name"], two["name"]} <= {m["name"] for m in (await client.get(url)).json()}


async def test_a_new_draft_that_fails_keeps_the_old_definitions(client, shop, monkeypatch):
    from app.services import metrics_service

    url = f"/api/sources/{shop.id}/metrics"
    before = (await client.get(url)).json()
    assert before

    async def broken(*args, **kwargs):
        raise RuntimeError("stopped half way")

    with monkeypatch.context() as patch:
        patch.setattr(metrics_service, "autogenerate_metrics", broken)
        with pytest.raises(RuntimeError):
            await client.post(f"{url}/autogenerate")
    assert (await client.get(url)).json() == before
    redone = await client.post(f"{url}/autogenerate")
    assert redone.status_code == 200 and redone.json()


async def test_confirming_twice_is_the_same_as_once(client, shop, db, test_user, person):  # noqa: F811
    from app.models import AuditEvent

    q = Query(dataset_id=shop.id, user_id=test_user.id, type="ai", input_text="Total?", generated_sql="SELECT 1")
    db.add(q)
    await db.commit()
    url = f"/api/queries/{q.id}/verify"
    sam = await person("Sam", "editor")

    async def verified(ask, **body) -> bool:
        return (await ask("POST", url, **body)).json()["is_verified"]

    assert await verified(client.request)  # a page from before the body was sent
    assert await verified(sam, json={"verified": True})
    await db.refresh(q)
    assert q.verified_by == test_user.id
    assert not await verified(client.request, json={"verified": False})
    assert not await verified(sam, json={"verified": False})
    await db.refresh(q)
    assert q.verified_at is None and q.verified_by is None
    logged = await db.scalars(select(AuditEvent.action).where(AuditEvent.action.like("query.%verified")))
    assert sorted(logged) == ["query.unverified", "query.verified"]


# ── What is kept ──────────────────────────────────────────────────────


async def _count(db, **of) -> int:
    return await db.scalar(select(func.count()).select_from(Query).filter_by(**of))


async def test_a_typed_query_is_kept_without_its_rows_and_a_dashboard_runs_it(client, shop, db):
    sql = "SELECT region, SUM(revenue) AS revenue FROM data GROUP BY 1 ORDER BY 1"
    answer = (await client.post("/api/queries/sql", json={"dataset_id": str(shop.id), "sql": sql})).json()
    rows = answer["result_data"]["rows"]
    assert len(rows) == 4
    q = await db.get(Query, uuid.UUID(answer["query_id"]))
    assert q.result_data == {"columns": ["region", "revenue"]}
    board = (await client.post("/api/dashboards", json={"name": "Shop"})).json()["id"]
    await client.post(f"/api/dashboards/{board}/charts", json={"query_id": answer["query_id"]})
    for _ in range(2):
        shown = (await client.get(f"/api/dashboards/{board}")).json()["widgets"][0]
        assert shown["result_data"]["rows"] == rows
    await db.refresh(q)
    assert q.result_data["current"]["rows"] == rows  # run once


async def _asked(db, shop, number, **attrs):
    """Questions a minute apart, newest first."""
    now = datetime.now(UTC)
    made = [
        Query(**{
            "dataset_id": shop.id, "user_id": shop.user_id, "type": "sql", "input_text": "SELECT 1", "generated_sql": "SELECT 1",
            "result_data": {"columns": ["a"], "rows": [[1]]}, "created_at": now - timedelta(minutes=i + 1), **attrs,
        })
        for i in range(number)
    ]
    db.add_all(made)
    await db.commit()
    return [q.id for q in made]


async def test_only_the_newest_typed_queries_are_kept(client, shop, db, monkeypatch):
    monkeypatch.setattr(stored_answers, "SQL_KEPT", 3)
    ids = await _asked(db, shop, 6)
    asked_ai = await _asked(db, shop, 6, type="ai")
    board = (await client.post("/api/dashboards", json={"name": "Shop"})).json()["id"]
    await client.post(f"/api/dashboards/{board}/charts", json={"query_id": str(ids[4])})
    res = await client.post("/api/queries/sql", json={"dataset_id": str(shop.id), "sql": "SELECT 2 AS b"})
    left = set(await db.scalars(select(Query.id).where(Query.type == "sql")))
    assert left == {uuid.UUID(res.json()["query_id"]), *ids[:2], ids[4]}  # the last one is on a dashboard
    assert await _count(db, type="ai") == len(asked_ai)


async def test_older_answers_lose_their_rows_and_nothing_else(client, shop, db, fake_ai, monkeypatch):
    monkeypatch.setattr(stored_answers, "ROWS_KEPT", 2)
    ids = await _asked(db, shop, 4, type="ai", input_text="Total?", ai_insight="One.", evidence={"rows_returned": 1})
    board = (await client.post("/api/dashboards", json={"name": "Shop"})).json()["id"]
    await client.post(f"/api/dashboards/{board}/charts", json={"query_id": str(ids[3])})
    fake_ai.replies = [plan()]
    await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "Revenue by region?"})

    async def stored(i):
        return await db.scalar(select(Query.result_data).where(Query.id == ids[i]))

    assert [await stored(i) for i in (0, 1, 2)] == [{"columns": ["a"], "rows": [[1]]}, {"columns": ["a"]}, {"columns": ["a"]}]
    assert (await stored(3))["rows"] == [[1]]
    mine = (await client.get(f"/api/queries/mine?dataset_id={shop.id}")).json()
    assert [q["result_data"].get("left_out", False) for q in mine] == [False, True, True, False, False]
    assert {q["insight"] for q in mine[:4]} == {"One."}


async def test_an_answer_that_lost_its_rows_is_not_given_again(client, shop, db, fake_ai):
    fake_ai.replies = [plan(), plan()]
    ask = {"dataset_id": str(shop.id), "question": "Revenue by region?"}
    first = (await client.post("/api/queries/ai", json=ask)).json()
    # SQLite stores whole seconds, and the dataset was loaded in this one.
    await db.execute(update(Query).values(created_at=datetime.now(UTC) + timedelta(seconds=5)))
    await db.commit()
    assert (await client.post("/api/queries/ai", json=ask)).json()["cache_hit"]
    await db.execute(update(Query).values(result_data={"columns": ["region", "revenue"]}))
    await db.commit()
    again = (await client.post("/api/queries/ai", json=ask)).json()
    assert not again["cache_hit"] and again["result_data"] == first["result_data"]


# ── Waiting ───────────────────────────────────────────────────────────


async def test_a_query_that_cannot_have_its_turn_is_a_429(client, shop, monkeypatch):
    async def busy(*args, **kwargs):
        raise query_service.Busy("Other queries are still running.")

    monkeypatch.setattr(query_service, "run_sql", busy)
    res = await client.post("/api/queries/sql", json={"dataset_id": str(shop.id), "sql": "SELECT 1"})
    assert res.status_code == 429 and res.headers["retry-after"] == "5" and "still running" in res.json()["detail"]


async def test_no_transaction_is_open_while_the_model_writes(db, test_user, shop, fake_ai, monkeypatch):
    """On the real database each one holds a connection, and there are twenty."""
    open_, real = [], fake_ai.complete

    async def complete(req):
        open_.append(db.in_transaction())
        return await real(req)

    monkeypatch.setattr(fake_ai, "complete", complete)
    fake_ai.replies = [plan(RICH), "Four regions sold similar amounts.", "The same, checked."]
    answer = await run_ai_query(
        db=db, user=test_user, dataset=shop, question="Revenue by region?", conversation_history=[], staged=True
    )
    await finish_wording(db, shop, answer.query_id)
    await db.execute(update(Query).values(verified_at=datetime.now(UTC)))
    await db.commit()
    await run_ai_query(db=db, user=test_user, dataset=shop, question="Revenue by region?", conversation_history=[])
    assert open_ == [False, False, False]
