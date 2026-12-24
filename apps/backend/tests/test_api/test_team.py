"""Roles, invites, workspaces and the activity log."""
from __future__ import annotations

import uuid
from datetime import UTC, datetime, timedelta

import pytest
import pytest_asyncio
from sqlalchemy import select

from app.main import app
from app.models import AuditEvent, Workspace, WorkspaceInvite
from app.services import audit
from app.services.auth_service import create_user
from app.utils.jwt import create_access_token


@pytest_asyncio.fixture
async def person(client, db):
    """Create someone and get their request function, optionally joined to the test workspace."""
    home = (await client.get("/api/workspaces")).json()[0]["id"]

    async def make(name="Sam", role=None, by=None):
        email = f"{name.lower()}-{uuid.uuid4().hex[:6]}@example.com"
        user = await create_user(db, name=name, email=email, password="long-enough-1")
        headers = {"Authorization": f"Bearer {create_access_token(str(user.id))}"}
        if role:
            res = await client.post("/api/team/invites", json={"email": email, "role": role}, headers=by or {})
            assert res.status_code == 201, res.text
            token = res.json()["url"].rsplit("/", 1)[1]
            assert (await client.post(f"/api/invites/{token}/accept", headers=headers)).status_code == 200
            headers["X-Workspace-Id"] = home

        async def call(method, url, **kw):
            return await client.request(method, url, headers=headers, **kw)

        call.user, call.headers = user, headers
        return call

    make.home = home
    return make


async def test_invite_and_join(client, person):
    sam = await person("Sam", "viewer")
    mine = (await sam("GET", "/api/workspaces")).json()
    assert [w["role"] for w in mine] == ["owner", "viewer"]
    team = (await client.get("/api/team")).json()
    assert [(m["role"], m["manageable"]) for m in team["members"]] == [("owner", False), ("viewer", True)]
    assert team["invites"] == []


async def test_invite_is_for_one_person_and_one_use(client, person, db):
    sam, eve = await person("Sam"), await person("Eve")
    res = await client.post("/api/team/invites", json={"email": sam.user.email, "role": "editor"})
    token = res.json()["url"].rsplit("/", 1)[1]
    stored = await db.scalar(select(WorkspaceInvite))
    assert token not in (stored.token_hash, stored.email)  # only a hash is kept
    assert (await client.get(f"/api/invites/{token}")).json()["email"] == sam.user.email
    assert (await eve("POST", f"/api/invites/{token}/accept")).status_code == 403
    assert (await sam("POST", f"/api/invites/{token}/accept")).status_code == 200
    assert (await sam("POST", f"/api/invites/{token}/accept")).status_code == 404


@pytest.fixture
def meanwhile(monkeypatch):
    """Do something after an Accept has read the invite and before it goes on."""
    from app.services import team_service

    real, waiting = team_service.find_invite, []

    async def find(db, token):
        row = await real(db, token)
        if waiting:
            await waiting.pop()()
        return row

    monkeypatch.setattr(team_service, "find_invite", find)
    return waiting.append


async def test_accept_pressed_twice_joins_once(client, person, meanwhile):
    sam = await person("Sam")
    res = await client.post("/api/team/invites", json={"email": sam.user.email, "role": "editor"})
    accept = f"/api/invites/{res.json()['url'].rsplit('/', 1)[1]}/accept"
    answers = []

    async def other_click():
        answers.append(await sam("POST", accept))

    meanwhile(other_click)
    answers.append(await sam("POST", accept))
    assert [a.status_code for a in answers] == [200, 200] and answers[0].json() == answers[1].json()
    log = (await client.get("/api/audit", params={"area": "team"})).json()["events"]
    assert [e["action"] for e in log].count("team.joined") == 1


async def test_an_invite_cancelled_at_that_moment_is_refused(client, person, meanwhile):
    sam = await person("Sam")
    made = (await client.post("/api/team/invites", json={"email": sam.user.email, "role": "editor"})).json()

    async def cancel():
        assert (await client.delete(f"/api/team/invites/{made['id']}")).status_code == 200

    meanwhile(cancel)
    res = await sam("POST", f"/api/invites/{made['url'].rsplit('/', 1)[1]}/accept")
    assert res.status_code == 404 and "Ask for a new one" in res.json()["detail"]
    assert [w["role"] for w in (await sam("GET", "/api/workspaces")).json()] == ["owner"]


async def test_an_invited_address_alone_opens_nothing(client, person):
    """Anyone can register an address they do not own. Only the link lets them in."""
    sam = await person("Sam")
    invite = (await client.post("/api/team/invites", json={"email": sam.user.email, "role": "editor"})).json()
    assert [w["role"] for w in (await sam("GET", "/api/workspaces")).json()] == ["owner"]
    for guess in (invite["id"], sam.user.email, str(sam.user.id)):
        assert (await sam("POST", f"/api/invites/{guess}/accept")).status_code == 404
    sam.headers["X-Workspace-Id"] = person.home
    assert (await sam("GET", "/api/sources")).status_code == 403


async def test_a_workspace_name_is_not_blank(client):
    assert (await client.put("/api/workspaces/current", json={"name": "   "})).status_code == 422
    assert (await client.put("/api/workspaces/current", json={"name": "  Shop  "})).json()["name"] == "Shop"


async def test_the_team_page_does_not_ask_once_per_person(client, person, test_engine):
    from sqlalchemy import event

    async def queries():
        seen = []

        def note(conn, cursor, statement, *rest):
            seen.append(statement)

        event.listen(test_engine.sync_engine, "before_cursor_execute", note)
        try:
            assert (await client.get("/api/team")).status_code == 200
        finally:
            event.remove(test_engine.sync_engine, "before_cursor_execute", note)
        return len(seen)

    before = await queries()
    for name in ("Ann", "Bob", "Cat"):
        await person(name, "viewer")
    assert await queries() == before


async def test_old_and_cancelled_invites_do_nothing(client, person, db):
    sam = await person("Sam")
    first = (await client.post("/api/team/invites", json={"email": sam.user.email})).json()
    second = (await client.post("/api/team/invites", json={"email": sam.user.email})).json()
    assert (await client.get(f"/api/invites/{first['url'].rsplit('/', 1)[1]}")).status_code == 404
    token = second["url"].rsplit("/", 1)[1]
    row = await db.scalar(select(WorkspaceInvite).where(WorkspaceInvite.id == uuid.UUID(second["id"])))
    row.expires_at = datetime.now(UTC) - timedelta(minutes=1)
    await db.commit()
    assert (await sam("POST", f"/api/invites/{token}/accept")).status_code == 404


async def test_strangers_get_nothing(client, person, shop):
    eve = await person("Eve")
    eve.headers["X-Workspace-Id"] = person.home
    for url in ("/api/sources", "/api/brief", "/api/team", "/api/audit", f"/api/sources/{shop.id}"):
        assert (await eve("GET", url)).status_code == 403
    del eve.headers["X-Workspace-Id"]
    assert (await eve("GET", f"/api/sources/{shop.id}")).status_code == 404
    eve.headers["X-Workspace-Id"] = "not-an-id"
    assert (await eve("GET", "/api/sources")).status_code == 403


# Everything that writes and is not listed here must refuse a viewer.
VIEWER_MAY = {
    ("POST", "/api/queries/ai"), ("POST", "/api/queries/sql"), ("POST", "/api/investigations"),
    ("POST", "/api/queries/{query_id}/wording"),  # finishes the answer to their own question
    ("DELETE", "/api/team/members/{user_id}"),  # leaving
    ("POST", "/api/api-keys"), ("DELETE", "/api/api-keys/{key_id}"),  # their own keys, with their own access
    ("POST", "/api/documents"), ("POST", "/api/documents/file"),  # like an investigation; deleting one needs an editor
    ("POST", "/api/reports"),  # the PDF of an investigation they can read
    ("POST", "/api/accuracy/try"),  # public: made-up data, no account, saves nothing (see test_accuracy.py)
}
NOT_BY_ROLE = ("/api/auth", "/api/internal", "/api/mcp", "/api/invites")


def _writes():
    return sorted(
        (method.upper(), path)
        for path, methods in app.openapi()["paths"].items() for method in methods
        if method in ("post", "put", "patch", "delete") and not path.startswith(NOT_BY_ROLE)
    )


async def test_every_write_route_refuses_a_viewer(person):
    """Reads the description of the API, so a route added tomorrow is covered too. None may be hidden from it."""
    sam = await person("Sam", "viewer")
    routes = _writes()
    assert len(routes) > 30
    for method, path in routes:
        url = path
        while "{" in url:
            url = url[: url.index("{")] + str(uuid.uuid4()) + url[url.index("}") + 1:]
        res = await sam(method, url)
        if (method, path) in VIEWER_MAY:
            assert res.status_code != 403, (method, path)
        elif res.status_code != 403:
            pytest.fail(f"{method} {path} answered {res.status_code} to a viewer")


async def test_viewer_can_read_and_ask(person, shop):
    sam = await person("Sam", "viewer")
    assert (await sam("GET", f"/api/sources/{shop.id}")).status_code == 200
    res = await sam("POST", "/api/queries/sql", json={"dataset_id": str(shop.id), "sql": "SELECT 1 AS one"})
    assert res.status_code == 200
    for url in ("/api/audit", "/api/audit/export", "/api/delivery", "/api/delivery/preview"):
        assert (await sam("GET", url)).status_code == 403


async def test_viewer_checks_a_document_but_cannot_delete_it(person, shop, monkeypatch):
    from app.services.documents import service

    async def later(check_id):
        pass

    monkeypatch.setattr(service, "run_impl", later)
    sam, ed = await person("Sam", "viewer"), await person("Ed", "editor")
    res = await sam("POST", "/api/documents", json={"dataset_id": str(shop.id), "text": "Revenue was 5,000."})
    assert res.status_code == 202
    url = f"/api/documents/{res.json()['id']}"
    assert (await sam("GET", url)).status_code == 200
    assert (await sam("DELETE", url)).status_code == 403
    assert (await ed("DELETE", url)).status_code == 200


async def test_viewer_prints_an_investigation_but_cannot_delete_it(person, db, shop, monkeypatch):
    from app.models.investigation import Investigation
    from app.workers import report_worker

    async def later(report_id):
        pass

    monkeypatch.setattr(report_worker, "generate_pdf_report_impl", later)
    row = Investigation(
        workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="Why?", status="done",
        params={}, result={"evidence": []},
    )
    db.add(row)
    await db.commit()
    sam = await person("Sam", "viewer")
    res = await sam("POST", "/api/reports", json={"investigation_id": str(row.id)})
    assert res.status_code == 202
    assert (await sam("GET", f"/api/reports/{res.json()['id']}")).status_code == 200
    assert (await sam("DELETE", f"/api/reports/{res.json()['id']}")).status_code == 403


async def test_editor_edits_but_does_not_manage(person, shop):
    ed = await person("Ed", "editor")
    assert (await ed("PUT", f"/api/sources/{shop.id}/notes", json={"notes": "x"})).status_code == 200
    assert (await ed("POST", "/api/team/invites", json={"email": "a@b.com"})).status_code == 403
    assert (await ed("GET", "/api/audit")).status_code == 403


async def test_admins_cannot_touch_admins_or_the_owner(client, person):
    ann = await person("Ann", "admin")
    bob = await person("Bob", "admin")
    vic = await person("Vic", "viewer", by=ann.headers)
    owner = next(m for m in (await client.get("/api/team")).json()["members"] if m["role"] == "owner")
    assert (await ann("PUT", f"/api/team/members/{bob.user.id}", json={"role": "viewer"})).status_code == 403
    assert (await ann("DELETE", f"/api/team/members/{bob.user.id}")).status_code == 403
    assert (await ann("DELETE", f"/api/team/members/{owner['id']}")).status_code == 409
    assert (await ann("PUT", f"/api/team/members/{owner['id']}", json={"role": "viewer"})).status_code == 403
    assert (await ann("PUT", f"/api/team/members/{vic.user.id}", json={"role": "admin"})).status_code == 403
    assert (await ann("PUT", f"/api/team/members/{vic.user.id}", json={"role": "editor"})).status_code == 200
    assert (await ann("PUT", f"/api/team/members/{ann.user.id}", json={"role": "admin"})).status_code == 403
    assert (await ann("POST", "/api/team/invites", json={"email": "z@z.com", "role": "admin"})).status_code == 403
    assert (await client.put(f"/api/team/members/{bob.user.id}", json={"role": "viewer"})).status_code == 200


async def test_leaving_and_being_removed_end_access(client, person):
    sam, ed = await person("Sam", "viewer"), await person("Ed", "editor")
    assert (await sam("DELETE", f"/api/team/members/{ed.user.id}")).status_code == 403
    assert (await sam("DELETE", f"/api/team/members/{sam.user.id}")).status_code == 200
    assert (await sam("GET", "/api/sources")).status_code == 403
    assert (await client.delete(f"/api/team/members/{ed.user.id}")).status_code == 200
    assert (await ed("GET", "/api/sources")).status_code == 403


async def test_a_key_opens_its_workspace_until_the_person_is_removed(client, person, shop):
    sam = await person("Sam", "viewer")
    key = (await sam("POST", "/api/api-keys", json={"name": "k"})).json()["plaintext"]
    call = {"jsonrpc": "2.0", "id": 1, "method": "tools/call", "params": {"name": "list_datasets", "arguments": {}}}
    bearer = {"Authorization": f"Bearer {key}"}
    res = (await client.post("/api/mcp", json=call, headers=bearer)).json()
    assert [d["name"] for d in res["result"]["structuredContent"]["datasets"]] == ["Shop orders"]
    await client.delete(f"/api/team/members/{sam.user.id}")
    res = (await client.post("/api/mcp", json=call, headers=bearer)).json()
    assert "no longer in its workspace" in res["error"]["message"]


async def test_activity_is_recorded_with_names(client, person, shop):
    sam = await person("Sam", "viewer")
    await client.put(f"/api/sources/{shop.id}/notes", json={"notes": "Revenue is net"})
    await sam("POST", "/api/queries/sql", json={"dataset_id": str(shop.id), "sql": "SELECT 1 AS one"})
    log = (await client.get("/api/audit")).json()["events"]
    assert [e["action"] for e in log[:4]] == ["query.sql", "dataset.rules_changed", "team.joined", "team.invited"]
    assert log[0]["actor"] == sam.user.email and log[0]["target"] == "SELECT 1 AS one"
    only = (await client.get("/api/audit", params={"area": "team"})).json()["events"]
    assert {e["action"] for e in only} == {"team.joined", "team.invited"}
    page = (await client.get("/api/audit", params={"limit": 1})).json()
    assert page["more"] and len(page["events"]) == 1
    at = page["events"][0]["at"]
    after = (await client.get("/api/audit", params={"limit": 1, "before": at})).json()
    assert (await client.get("/api/audit", params={"limit": 1, "before": at.split("+")[0]})).json() == after
    assert after["events"][0]["id"] == log[1]["id"]


async def test_an_action_that_fails_is_not_recorded_as_done(client, shop):
    res = await client.post(f"/api/sources/{shop.id}/metrics",
                            json={"kind": "measure", "name": "bad", "expression": "SUM(nope)"})
    assert res.status_code == 400
    log = (await client.get("/api/audit")).json()["events"]
    assert "metric.created" not in [e["action"] for e in log]


async def test_export_cannot_run_formulas(client, shop, db):
    db.add(AuditEvent(workspace_id=shop.workspace_id, actor="=cmd@x.com", action="query.asked",
                      target='=HYPERLINK("http://bad")', detail={}, via="web", created_at=datetime.now(UTC)))
    await db.commit()
    text = (await client.get("/api/audit/export")).text
    assert "'=HYPERLINK" in text and "'=cmd@x.com" in text
    assert not any(cell.startswith(("=", "\"=")) for line in text.splitlines() for cell in line.split(","))


def test_only_listed_actions_can_be_recorded():
    with pytest.raises(ValueError):
        audit.record(None, None, None, "made.up")


async def test_sign_in_is_recorded(client, anon_client, test_user):
    res = await anon_client.post("/api/auth/login", json={"email": test_user.email, "password": "testpassword123"})
    assert res.status_code == 200
    log = (await client.get("/api/audit", params={"area": "auth"})).json()["events"]
    assert [e["label"] for e in log] == ["Signed in"]


async def test_a_mistyped_address_is_explained(client):
    for wrong in ("a@b", "ann", ""):
        res = await client.post("/api/team/invites", json={"email": wrong})
        assert res.status_code == 422
        assert res.json()["detail"][0]["msg"] == "Enter a full email address, such as name@example.com."


async def test_activity_pages_leave_nothing_out(client, db, test_user):
    """Several things saved together can carry the same time, and a page must not end between them."""
    ws = await db.scalar(select(Workspace).where(Workspace.owner_id == test_user.id))
    at = datetime(2026, 12, 1, tzinfo=UTC)
    for i, moment in enumerate([at, at + timedelta(1), at + timedelta(1), at + timedelta(1), at + timedelta(2)]):
        audit.record(db, ws.id, test_user, "goal.created", f"g{i}")
        await db.flush()
        event = await db.scalar(select(AuditEvent).where(AuditEvent.target == f"g{i}"))
        event.created_at = moment
    await db.commit()
    seen, before = [], None
    while True:
        page = (await client.get("/api/audit", params={"limit": 2, **({"before": before} if before else {})})).json()
        seen += [e["target"] for e in page["events"]]
        if not page["more"]:
            break
        before = page["events"][-1]["at"]  # as the site does it
    assert sorted(seen) == ["g0", "g1", "g2", "g3", "g4"] and seen[0] == "g4" and seen[-1] == "g0"
