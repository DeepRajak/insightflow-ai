"""Questions over the API: staged answers, the person's own list, usage, and SQL that must not get through."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import polars as pl
import pytest
from sqlalchemy import select, update

from app.config import settings
from app.models.query import Query
from app.services import dashboard_service, query_service
from app.services.ai import budget
from app.services.ai.service import run_ai_query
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
    assert after["used"] == before["used"] + 1 and after["limit"] == settings.WORKSPACE_DAILY_AI_CEILING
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
    assert (await client.post(f"/api/queries/{q.id}/pin")).json()["is_pinned"]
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
