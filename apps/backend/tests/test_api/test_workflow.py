"""The main path through the API, signed in as the owner of the shop dataset."""
from __future__ import annotations

import uuid

import pytest
from sqlalchemy import select

from app.models import Insight, Investigation, Query
from app.services import insights_service
from app.services.investigation import service as investigations


async def test_pipeline_result(shop, db):
    assert shop.eda_status == "done"
    assert shop.pulse["metrics"][0]["key"] == "revenue"
    assert shop.pulse["partial_left_out"] is True
    assert shop.pulse["metrics"][0]["change_pct"] == pytest.approx(-16.3, abs=0.5)


async def test_scan_reports_the_drop_once(shop, db):
    found = await insights_service.scan_dataset(db, shop)
    assert len(found) == 1  # revenue, quantity and row count fell together
    assert found[0].kind == "anomaly"
    assert "West / Gadget Pro" in found[0].narrative
    assert await insights_service.scan_dataset(db, shop) == []


async def test_brief_then_investigate(client, shop, db):
    await insights_service.scan_dataset(db, shop)
    brief = (await client.get("/api/brief")).json()
    lead = brief["lead"]
    assert "West / Gadget Pro" in lead["text"]
    assert brief["pulse"][0]["dataset_name"] == "Shop orders"

    row = Investigation(
        workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
        status="running", params={}, steps=[], insight_id=uuid.UUID(lead["id"]),
    )
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)
    body = (await client.get(f"/api/investigations/{row.id}")).json()
    assert body["status"] == "done" and body["verdict"] == "solid"
    assert [p["segment"] for p in body["result"]["path"]] == ["West", "Gadget Pro"]
    assert len(body["steps"]) >= 3
    brief = (await client.get("/api/brief")).json()
    assert brief["lead"]["investigation_id"] == str(row.id)


async def test_start_checks_the_insight_and_dataset(client, shop, monkeypatch):
    started = []

    async def record(investigation_id):
        started.append(investigation_id)

    monkeypatch.setattr(investigations, "run_investigation_impl", record)
    ok = await client.post("/api/investigations", json={"dataset_id": str(shop.id)})
    assert ok.status_code == 202 and started == [ok.json()["id"]]
    missing = await client.post("/api/investigations", json={"dataset_id": str(uuid.uuid4())})
    assert missing.status_code == 404
    wrong = await client.post(
        "/api/investigations", json={"dataset_id": str(shop.id), "insight_id": str(uuid.uuid4())}
    )
    assert wrong.status_code == 404


async def test_snoozed_insight_comes_back(client, shop, db):
    await insights_service.scan_dataset(db, shop)
    ins = await db.scalar(select(Insight))
    res = await client.post(f"/api/insights/{ins.id}/snooze", json={"days": 3})
    assert res.status_code == 200
    assert (await client.get("/api/brief")).json()["lead"] is None
    await db.refresh(ins)
    assert ins.dismissed_at is None and ins.snoozed_until is not None


async def test_verified_answer_is_reused(client, shop, db, test_user, fake_ai):
    q = Query(
        dataset_id=shop.id, user_id=test_user.id, type="ai", input_text="Total revenue?",
        generated_sql='SELECT SUM("revenue") AS revenue FROM data', chart_config={"chart_type": "table"},
        result_data={"columns": [], "rows": []},
    )
    db.add(q)
    await db.commit()
    assert (await client.post(f"/api/queries/{q.id}/verify")).json()["is_verified"] is True
    fake_ai.replies = ["Done."]  # only the sentence: no SQL is written by the model
    body = (await client.post(
        "/api/queries/ai", json={"dataset_id": str(shop.id), "question": "what is the total revenue"}
    )).json()
    assert body["evidence"]["grade"] == "verified"
    undone = await client.post(f"/api/queries/{q.id}/verify", json={"verified": False})
    assert undone.json()["is_verified"] is False


async def test_business_rules_reach_the_model(client, shop, fake_ai):
    res = await client.put(f"/api/sources/{shop.id}/notes", json={"notes": "Week starts on Sunday"})
    assert res.status_code == 200, res.text
    await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "Revenue?"})
    first = fake_ai.requests[0]
    assert "Week starts on Sunday" in (first.cacheable_prefix or "") + first.user_prompt


async def test_measures_must_run(client, shop):
    url = f"/api/sources/{shop.id}/metrics"
    bad = await client.post(url, json={"kind": "measure", "name": "x", "expression": 'SUM("nope")'})
    assert bad.status_code == 400 and "nope" in bad.json()["detail"]
    good = await client.post(url, json={"kind": "measure", "name": "aov", "expression": 'AVG("revenue")'})
    assert good.status_code == 201, good.text


async def test_connection_test_reads_its_body_and_blocks_private_hosts(client):
    """This route used to answer 422 to every request."""
    res = await client.post("/api/sources/api/test", json={"name": "x", "url": "http://169.254.169.254/latest/meta-data"})
    assert res.status_code == 200, res.text
    assert res.json()["ok"] is False and "private address" in res.json()["message"]
    res = await client.post("/api/sources/database/test", json={
        "name": "x", "source_type": "postgres", "host": "127.0.0.1", "port": 5432,
        "database": "d", "username": "u", "password": "p", "table": "t",
    })
    assert res.status_code == 200, res.text
    assert "private address" in res.json()["message"]


def test_sample_shop_has_one_thing_to_find():
    from datetime import date

    from app.services import sample_data

    a = sample_data.build(date(2026, 12, 23))
    assert a.equals(sample_data.build(date(2026, 12, 23)))
    assert 4000 < len(a) < 40000


async def test_pipeline_survives_the_measures_a_model_really_writes(shop, db, fake_ai):
    from sqlalchemy import delete

    from app.models import Metric
    from app.services import pipeline

    await db.execute(delete(Metric).where(Metric.dataset_id == shop.id))
    base = {"kind": "measure", "data_type": "numeric", "description": ""}
    fake_ai.replies = [{"metrics": [
        {**base, "name": "order_count", "expression": 'COUNT(DISTINCT "order_id")', "format": "count"},
        {**base, "name": "largest_order", "expression": 'MAX("revenue")', "format": "currency"},
        {**base, "name": "average_order_value", "format": "currency",
         "expression": 'SUM("revenue") / COUNT(DISTINCT "order_id")'},
        {**base, "name": "broken", "expression": 'SUM("nope")', "format": "none"},
        {**base, "name": "not_a_measure", "expression": '"revenue"', "format": "none"},
    ]}, "Orders from a shop."]
    await pipeline.refresh_dataset(db, shop, introduce=True)
    kpis = {k["label"]: k["value"] for k in shop.kpis}
    assert kpis["Order count"] == shop.row_count
    names = set((await db.scalars(select(Metric.name).where(Metric.dataset_id == shop.id))).all())
    assert names == {"order_count", "largest_order", "average_order_value"}
    assert "average_order_value" in [m["key"] for m in shop.pulse["metrics"]]
