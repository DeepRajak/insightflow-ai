"""The MCP server, spoken to the way current and older clients do."""
from __future__ import annotations

import json

import pytest
import pytest_asyncio

MODERN = "2026-07-28"
META = {
    "io.modelcontextprotocol/protocolVersion": MODERN,
    "io.modelcontextprotocol/clientInfo": {"name": "test", "version": "1"},
    "io.modelcontextprotocol/clientCapabilities": {},
}


@pytest_asyncio.fixture
async def rpc(client):
    key = (await client.post("/api/api-keys", json={"name": "test"})).json()["plaintext"]

    async def call(method, params=None, *, modern=True, headers=None, **body):
        send = {"Authorization": f"Bearer {key}", "Accept": "application/json, text/event-stream"}
        params = dict(params or {})
        if modern:
            params["_meta"] = META
            send |= {"MCP-Protocol-Version": MODERN, "Mcp-Method": method}
            if method == "tools/call":
                send["Mcp-Name"] = params["name"]
        send |= headers or {}
        payload = {"jsonrpc": "2.0", "id": 1, "method": method, "params": params, **body}
        return await client.post("/api/mcp", content=json.dumps(payload), headers=send)

    return call


async def test_discover_and_list(rpc):
    found = (await rpc("server/discover")).json()["result"]
    assert found["supportedVersions"] == [MODERN] and found["resultType"] == "complete"
    tools = (await rpc("tools/list")).json()["result"]["tools"]
    assert "investigate_change" in [t["name"] for t in tools]
    assert all(t["inputSchema"]["type"] == "object" for t in tools)


async def test_older_clients_can_connect(rpc):
    res = (await rpc("initialize", {"protocolVersion": "2025-06-18"}, modern=False)).json()["result"]
    assert res["protocolVersion"] == "2025-06-18"
    assert "resultType" not in (await rpc("tools/list", modern=False)).json()["result"]


async def test_investigate_through_mcp(rpc, shop):
    res = await rpc("tools/call", {"name": "investigate_change", "arguments": {"dataset_id": str(shop.id)}})
    body = res.json()["result"]
    assert body["isError"] is False
    data = body["structuredContent"]
    assert data == json.loads(body["content"][0]["text"])
    assert [p["segment"] for p in data["where"]] == ["West", "Gadget Pro"]
    assert {type(e["used"]) for e in data["evidence"]} == {bool} == {type(c["can_lower"]) for c in data["checks"]}


async def test_an_investigation_from_before_has_fewer_details(rpc, shop, monkeypatch):
    from app.services.investigation import service as investigations

    really_run = investigations.run_investigation

    async def older(db, row):
        await really_run(db, row)
        row.result = {
            **row.result, "checks": [{k: v for k, v in c.items() if k != "can_lower"} for c in row.result["checks"]],
            "evidence": [{k: v for k, v in e.items() if k != "used"} for e in row.result["evidence"]],
        }

    monkeypatch.setattr(investigations, "run_investigation", older)
    res = await rpc("tools/call", {"name": "investigate_change", "arguments": {"dataset_id": str(shop.id)}})
    data = res.json()["result"]["structuredContent"]
    assert data["evidence"] and data["checks"] and "used" not in data["evidence"][0] and "can_lower" not in data["checks"][0]


async def test_sql_mistakes_come_back_as_tool_results(rpc, shop):
    args = {"dataset_id": str(shop.id), "sql": "DROP TABLE data"}
    body = (await rpc("tools/call", {"name": "run_sql", "arguments": args})).json()["result"]
    assert body["isError"] is True


async def test_rejections(rpc, client):
    assert (await client.post("/api/mcp", json={})).status_code == 401
    assert (await rpc("tools/list", headers={"Origin": "https://evil.example"})).status_code == 403
    mismatch = await rpc("tools/list", headers={"Mcp-Method": "tools/call"})
    assert mismatch.status_code == 400 and mismatch.json()["error"]["code"] == -32020
    unknown = await rpc("nope")
    assert unknown.status_code == 404 and unknown.json()["error"]["code"] == -32601
    old = {**META, "io.modelcontextprotocol/protocolVersion": "1999-01-01"}
    res = await rpc("tools/list", params={"_meta": old}, modern=False)
    assert res.status_code == 400 and res.json()["error"]["data"]["supported"] == [MODERN]
    assert (await rpc("tools/call", {"name": "nope"})).json()["error"]["code"] == -32602


async def test_answers_say_when_the_data_was_loaded(rpc, shop, fake_ai):
    from tests.test_services.test_answers import plan

    ds = {"dataset_id": str(shop.id)}
    fake_ai.replies = [plan()]
    for name, extra in (
        ("ask_dataset", {"question": "Revenue by region?"}), ("run_sql", {"sql": "SELECT 1 AS a"}),
        ("describe_dataset", {}), ("investigate_change", {}),
    ):
        body = (await rpc("tools/call", {"name": name, "arguments": {**ds, **extra}})).json()["result"]
        assert not body["isError"], body
        assert body["structuredContent"]["data_loaded_at"][:10] == str(shop.last_refreshed)[:10], name


async def test_wrong_arguments_are_explained(rpc, shop):
    async def say(name, args):
        body = (await rpc("tools/call", {"name": name, "arguments": args})).json()["result"]
        assert body["isError"]
        return body["content"][0]["text"]

    ds = {"dataset_id": str(shop.id)}
    assert await say("investigate_change", {**ds, "grain": "year"}) == "grain must be one of: day, week, month."
    assert await say("run_sql", {**ds, "sql": ["SELECT 1"]}) == "sql must be a string."
    assert "at most 2,000 characters" in await say("ask_dataset", {**ds, "question": "why " * 600})
    assert "at most 20,000 characters" in await say("run_sql", {**ds, "sql": "SELECT 1" + " " * 20_000})
    odd = await rpc("tools/call", {"name": "run_sql", "arguments": ["SELECT 1"]})
    assert odd.json()["error"]["code"] == -32602
    assert (await rpc("tools/list", {"_meta": []}, modern=False)).status_code == 200


async def test_a_pile_of_investigations_is_refused(rpc, shop, db, test_user):
    from app.models.investigation import Investigation
    from app.services.investigation.service import MAX_OPEN

    db.add_all(
        Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=test_user.id, title="x", status="queued", params={}, steps=[])
        for _ in range(MAX_OPEN)
    )
    await db.commit()
    res = await rpc("tools/call", {"name": "investigate_change", "arguments": {"dataset_id": str(shop.id)}})
    assert "already waiting" in res.json()["result"]["content"][0]["text"]


@pytest.mark.parametrize("tool", ["investigate_change", "check_figures"])
async def test_a_run_that_breaks_is_closed(rpc, shop, db, fake_ai, monkeypatch, tool):
    """One that stayed open would count towards the limit, and the site would show it as running."""
    from sqlalchemy import select

    from app.models import DocumentCheck, Investigation
    from app.services.documents import service as documents
    from app.services.investigation import service as investigations

    async def breaks(db, row):
        row.status = "running"
        await db.commit()
        raise KeyError("a bug that quotes ada@mail.test")

    monkeypatch.setattr(investigations if tool == "investigate_change" else documents, "_work", breaks)
    args = {"dataset_id": str(shop.id), **({"text": "Revenue was $1,234 in March."} if tool == "check_figures" else {})}
    res = (await rpc("tools/call", {"name": tool, "arguments": args})).json()["result"]
    assert res["isError"] and "ada@" not in res["content"][0]["text"]
    kind = Investigation if tool == "investigate_change" else DocumentCheck
    row = (await db.execute(select(kind.status, kind.error, kind.completed_at))).one()
    assert row.status == "failed" and "ada@" not in row.error and row.completed_at


async def test_a_message_that_cannot_be_stored_is_refused(rpc, shop):
    """Half of a character pair is valid in JSON and nowhere else."""
    args = {"dataset_id": str(shop.id), "sql": "SELECT '\ud83d' AS a"}
    res = await rpc("tools/call", {"name": "run_sql", "arguments": args})
    assert res.status_code == 400 and res.json()["error"]["code"] == -32700


async def test_the_brief_says_which_source_stopped_and_what_did_not_fit(rpc, shop, db):
    from app.models.insight import Insight
    from app.services.brief_service import SHOWN

    shop.source_error = "The database refused the password."
    db.add_all(
        Insight(workspace_id=shop.workspace_id, dataset_id=shop.id, kind="change", severity="info", narrative=f"Finding {i}")
        for i in range(SHOWN + 2)
    )
    await db.commit()
    brief = (await rpc("tools/call", {"name": "get_brief"})).json()["result"]["structuredContent"]
    assert brief["stopped_sources"] == [
        {"dataset_id": str(shop.id), "dataset_name": shop.name, "problem": "The database refused the password."}
    ]
    assert len(brief["findings"]) == SHOWN and brief["more_findings"] >= 2
