"""When a finding ends: somebody writes down what it turned out to be, or newer data replaces it."""
from __future__ import annotations

import uuid
from datetime import UTC, date, datetime, timedelta

import polars as pl
import pytest
from sqlalchemy import select
from sqlalchemy.dialects.postgresql.asyncpg import dialect as asyncpg

from app.models import AuditEvent, DeliveryChannel, Goal, Insight, Investigation, Workspace
from app.services import brief_service, delivery_service, insights_service, mcp_tools, query_service
from app.services.auth_service import create_user
from app.services.investigation import service as investigations
from app.utils.jwt import create_access_token
from tests.data.shop import LAST_WEEK, shop_frame

SAID = "The supplier, Harlow & Sons, sent nothing for a week"
WEEK = timedelta(days=7)


def _result(place="Gadget Pro", start=LAST_WEEK, metric="revenue"):
    return {
        "scope": {"metric": metric, "current": {"start": start.isoformat(), "label": f"week of {start:%d %b}", "phrase": f"the week of {start:%d %b}"}},
        "path": [{"dimension": "region", "segment": "West"}, {"dimension": "product", "segment": place}] if place else [],
        "verdict": "solid", "evidence": [], "story": {"headline": "h"},
    }


@pytest.fixture
def add(db, shop):
    async def _add(**values):
        row = Investigation(**{
            "workspace_id": shop.workspace_id, "dataset_id": shop.id, "user_id": shop.user_id, "title": "t",
            "status": "done", "params": {}, "steps": [], "result": _result(), "completed_at": datetime.now(UTC), **values,
        })
        db.add(row)
        await db.commit()
        return row

    return _add


@pytest.fixture
def say(client):
    async def _say(row, text):
        return await client.put(f"/api/investigations/{row.id}/outcome", json={"text": text})

    return _say


@pytest.fixture
def listed(client, db, shop):
    """The findings in the Brief, after checking that everything else agrees on how many there are."""
    async def _listed():
        brief = (await client.get("/api/brief")).json()
        shown = ([brief["lead"]] if brief["lead"] else []) + brief["stories"]
        assert (await client.get("/api/insights/unread/count")).json() == {"count": len(shown)}
        assert len((await client.get("/api/insights")).json()) == len(shown)
        ws = await db.get(Workspace, shop.workspace_id)
        assert len((await delivery_service.compose(db, ws))["findings"]) == len(shown)
        assert len((await mcp_tools._brief(db, None, ws, {}))["findings"]) == len(shown)
        return shown

    return _listed


# ── What it turned out to be ──────────────────────────────────────────


async def test_write_change_and_take_away_an_outcome(client, add, say, db, test_user):
    row = await add()
    assert (await client.get(f"/api/investigations/{row.id}")).json()["outcome"] is None
    res = await say(row, f"  {SAID}\n")
    assert res.status_code == 200, res.text
    said = res.json()["outcome"]
    assert (said["text"], said["by"]) == (SAID, test_user.name) and datetime.fromisoformat(said["at"])
    assert (await client.get(f"/api/investigations/{row.id}")).json()["outcome"]["text"] == SAID
    assert [i["outcome"] for i in (await client.get("/api/investigations")).json()] == [SAID]

    assert (await say(row, SAID)).status_code == 200  # the same again is not news
    assert (await say(row, "x" * 500)).json()["outcome"]["text"] == "x" * 500
    assert (await say(row, "  ")).json() == {"outcome": None}
    assert (await client.get("/api/investigations")).json()[0]["outcome"] is None
    log = (await db.scalars(select(AuditEvent).where(AuditEvent.action.startswith("investigation.outcome")).order_by(AuditEvent.created_at))).all()
    assert [e.action.split(".")[1] for e in log] == ["outcome", "outcome", "outcome_removed"]
    assert not any("Harlow" in f"{e.target} {e.detail}" for e in log)
    events = (await client.get("/api/audit")).json()["events"]
    assert {e["target_id"] for e in events if e["action"].startswith("investigation.")} == {str(row.id)}


async def test_what_an_outcome_refuses(client, anon_client, add, say, db):
    row = await add()
    res = await say(row, "x" * 501)
    assert res.status_code == 422 and res.json()["detail"][0]["msg"] == "Keep it to 500 characters." and "xxx" not in res.text
    assert (await client.put(f"/api/investigations/{row.id}/outcome", json={})).status_code == 422
    for status in ("queued", "running", "failed"):
        assert (await say(await add(status=status, result=None), "Out of stock")).status_code == 409
    assert (await client.put(f"/api/investigations/{uuid.uuid4()}/outcome", json={"text": "a"})).status_code == 404


async def test_only_an_editor_of_that_workspace(client, add, db, shop):
    from app.models import WorkspaceMember

    row = await add()
    for role, status in (("viewer", 403), ("editor", 200), (None, 404)):
        user = await create_user(db, name="Sam", email=f"{uuid.uuid4().hex[:6]}@example.com", password="long-enough-1")
        headers = {"Authorization": f"Bearer {create_access_token(str(user.id))}"}
        if role:
            db.add(WorkspaceMember(workspace_id=shop.workspace_id, user_id=user.id, role=role))
            await db.commit()
            headers["X-Workspace-Id"] = str(shop.workspace_id)
        res = await client.put(f"/api/investigations/{row.id}/outcome", json={"text": "Stock"}, headers=headers)
        assert res.status_code == status, (role, res.text)


async def test_an_outcome_is_never_on_a_public_link(client, anon_client, add, say):
    before, row = await add(result=_result(start=LAST_WEEK - WEEK)), await add()
    await say(before, f"{SAID} before")
    await say(row, SAID)
    assert len((await client.get(f"/api/investigations/{row.id}")).json()["earlier"]) == 1
    url = (await client.post(f"/api/investigations/{row.id}/share", json={"days": 7})).json()["url"]
    res = await anon_client.get(f"/s/{url.rsplit('/', 1)[1]}")
    assert res.status_code == 200 and res.json()["title"] == "t"
    assert "Harlow" not in res.text and not {"outcome", "earlier"} & {*res.json(), *res.json()["result"]}


async def test_the_pdf_has_the_outcome(shop, db, monkeypatch):
    from app.models.report import Report
    from app.services import pdf_service

    row = Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
                        status="running", params={}, steps=[])
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)

    async def page():
        report = Report(workspace_id=shop.workspace_id, options={})
        template, ctx = await pdf_service._investigation_page(db, report, str(row.id))
        return pdf_service._env.get_template(template).render(name="t", **ctx)

    assert "What it turned out to be" not in await page()
    await investigations.set_outcome(db, row, "Harlow <b>& Sons", shop.user_id)
    await db.commit()
    row.result = {**row.result, "evidence": [
        *[{k: v for k, v in e.items() if k != "used"} for e in row.result["evidence"]],
        {"id": "E98", "title": "Revenue by colour", "sql": "SELECT 98", "columns": ["a"], "rows": [[1]], "used": False},
        {"id": "E99", "title": "Revenue by size", "sql": "SELECT 99", "columns": ["a"], "rows": [[1]], "used": False},
    ]}
    row.result["checks"] = [*row.result["checks"], {"id": "x", "title": "Size?", "status": "pass", "detail": "No.", "evidence": "E99"}]
    await db.commit()
    text = await page()
    receipts, also = text.split("Also looked at")
    assert "Revenue by colour" in also and "SELECT 98" not in text  # its title is enough
    assert 'id="E99"' in receipts and "SELECT 99" in receipts and "Revenue by size" not in also  # a check points to it
    assert "Harlow &lt;b&gt;&amp; Sons" in text and "Written by Test User on" in text


# ── Last time ─────────────────────────────────────────────────────────


async def test_earlier_ones_of_the_same_measure_and_place(client, add):
    def ago(weeks, **kw):
        return _result(start=LAST_WEEK - weeks * WEEK, **kw)

    for weeks in (4, 1, 3, 2):
        await add(result=ago(weeks), outcome=f"{weeks} ago", title=f"t{weeks}")
    await add(result=ago(1, place="Cable"), outcome="another place")
    await add(result=ago(1, metric="quantity"), outcome="another measure")
    await add(result=ago(1), outcome=None)
    await add(result=ago(-1), outcome="later")
    await add(result=ago(1), status="failed", outcome="failed")
    row = await add()
    found = (await client.get(f"/api/investigations/{row.id}")).json()["earlier"]
    assert [e["outcome"] for e in found] == ["1 ago", "2 ago", "3 ago"]
    week = LAST_WEEK - WEEK
    assert (found[0]["title"], found[0]["period"], set(found[0])) == ("t1", f"the week of {week:%d %b}", {"id", "title", "period", "outcome"})
    nowhere = await add(result=_result(place=None))
    running = await add(status="running", result=None)
    for other in (nowhere, running):
        assert (await client.get(f"/api/investigations/{other.id}")).json()["earlier"] == []


# ── When a finding ends ───────────────────────────────────────────────


async def test_an_outcome_ends_the_finding_and_taking_it_away_brings_it_back(client, shop, db, add, say, listed):
    await insights_service.scan_dataset(db, shop)
    [found] = await listed()
    row = await add(insight_id=uuid.UUID(found["id"]))
    twin = await add(insight_id=uuid.UUID(found["id"]))
    for text in ("Out of stock", "Out of stock in the West"):
        await say(row, text)
        assert await listed() == []
    assert await insights_service.scan_dataset(db, shop) == []  # known, so it is not found again
    await say(twin, "Same")
    await say(row, None)
    assert await listed() == []  # the other one still says how it ended
    await say(twin, None)
    assert [s["id"] for s in await listed()] == [found["id"]]
    await say(row, "Out of stock")
    assert await listed() == []
    assert (await client.delete(f"/api/investigations/{row.id}")).status_code == 200
    assert len(await listed()) == 1


async def test_a_newer_week_ends_a_change_for_good(client, load, shop, db, add, say, listed):
    await insights_service.scan_dataset(db, shop)
    [old] = await listed()
    row = await add(insight_id=uuid.UUID(old["id"]))
    await say(row, "Out of stock")
    await load(shop_frame(extra_days=9), into=shop)  # one more whole week, back to normal or not
    await insights_service.scan_dataset(db, shop)
    now = await listed()
    assert old["id"] not in [s["id"] for s in now]
    await say(row, None)
    assert [s["id"] for s in await listed()] == [s["id"] for s in now]


async def test_the_same_data_again_ends_nothing(load, shop, db, listed):
    await insights_service.scan_dataset(db, shop)
    before = await listed()
    await load(shop_frame(extra_days=5), into=shop)  # more days, and no newer whole week
    await insights_service.scan_dataset(db, shop)
    assert await listed() == before and len(before) == 1


async def test_a_failed_scan_hides_nothing(load, shop, db, listed, monkeypatch):
    await insights_service.scan_dataset(db, shop)
    before = await listed()
    await load(shop_frame(extra_days=9), into=shop)

    async def down(*args, **kwargs):
        raise query_service.QueryError("no")

    monkeypatch.setattr(query_service, "run_sql", down)
    assert await insights_service.scan_dataset(db, shop) == []
    assert await listed() == before


async def test_a_change_by_day_ends_although_weeks_are_watched_now(shop, db, listed):
    def change(day, metric="revenue"):
        return Insight(
            dataset_id=shop.id, workspace_id=shop.workspace_id, kind="trend", severity="info", narrative=f"{metric} {day}",
            evidence_data={"metric": metric, "grain": "day", "period": {"start": day.isoformat()}},
        )

    last = LAST_WEEK + timedelta(days=8)  # the shop's data ends here
    db.add_all([change(last - WEEK), change(last), change(last - WEEK, "no such measure")])
    await db.commit()
    await insights_service.scan_dataset(db, shop)
    shown = [s["text"] for s in await listed() if s["kind"] == "trend"]
    assert sorted(shown) == sorted([f"revenue {last}", f"no such measure {last - WEEK}"])


async def test_no_new_records_ends_when_there_are_some(load, shop, db, listed):
    async def stale():
        shop.source_type = "postgres"  # only a connected source is expected to keep producing records
        await db.commit()
        await insights_service.scan_dataset(db, shop)
        return [s["data"]["last_record"] for s in await listed() if s["kind"] == "stale"]

    # The made-up shop ends in August 2026, long before any day these tests run on.
    assert await stale() == await stale() == ["2026-08-04"]
    shop.source_type = "parquet"
    await load(shop_frame(extra_days=4), into=shop)
    assert await stale() == ["2026-08-06"]


async def test_a_change_in_the_data_ends_with_the_next_load_without_it(load, shop, db, listed):
    async def changes(frame):
        await load(frame, into=shop)
        await insights_service.scan_dataset(db, shop)
        return [s["text"] for s in await listed() if s["kind"] == "data_change"]

    half = shop_frame().filter(pl.col("order_date") > date(2026, 5, 1))
    assert len(await changes(half)) == 1
    assert await insights_service.scan_dataset(db, shop) == [] and len(await listed()) > 0
    assert await changes(half) == []


async def test_a_goal_finding_ends_with_its_status(load, shop, db, listed):
    goal = Goal(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id,
                metric="revenue", grain="week", target=10_000_000, direction="at_least")
    db.add(goal)
    await db.commit()

    async def news(target=None, frame=None):
        goal.target = target or goal.target
        await db.commit()
        await load(shop_frame() if frame is None else frame, into=shop)
        return [s for s in await listed() if s["kind"] == "goal"]

    [behind] = await news()
    assert "is behind" in behind["text"] and "so_far" in behind["sql"]
    assert [s["id"] for s in await news()] == [behind["id"]]
    assert [s["id"] for s in await news(frame=shop_frame().drop("revenue"))] == [behind["id"]]  # cannot be told
    [met] = await news(target=1)
    assert "reached" in met["text"]
    [again] = await news(target=10_000_000)  # behind once more is news once more
    assert "is behind" in again["text"] and again["id"] != behind["id"]
    await db.delete(goal)
    await db.commit()
    await load(shop_frame(), into=shop)
    assert [s for s in await listed() if s["kind"] == "goal"] == []


def test_what_postgres_is_asked():
    """The tests run on SQLite. This at least shows what production is sent."""
    about, result = Insight.evidence_data, Investigation.result
    findings = select(Insight.id).where(
        insights_service.not_replaced(), about["metric"].as_string() == "revenue", about[("period", "start")].as_string() < "2026",
    )
    before = select(result[("scope", "current")], result["path"]).where(result[("scope", "current", "start")].as_string() <= "2026")
    first, second = (str(q.compile(dialect=asyncpg())) for q in (findings, before))
    assert "evidence_data ->> $" in first and "evidence_data #>> $" in first and "result #>> $" in second
    assert "investigations.outcome_at = insights.retired_at" in first and "JSON_" not in first + second


# ── The finding an investigation belongs to ───────────────────────────


async def _run(db, shop, **params):
    row = Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
                        status="queued", params=params, steps=[])
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)
    return row


async def test_an_investigation_finds_its_finding(client, shop, db):
    await insights_service.scan_dataset(db, shop)
    found = await db.scalar(select(Insight))
    for params in ({"metric": "quantity"}, {"grain": "month"}, {"period": (LAST_WEEK - WEEK).isoformat()}):
        assert (await _run(db, shop, **params)).insight_id is None, params
    first, second = await _run(db, shop, compare_to="previous"), await _run(db, shop)
    assert first.insight_id == found.id and second.insight_id is None  # it has one already
    lead = (await client.get("/api/brief")).json()["lead"]
    assert lead["investigation_id"] == str(first.id) and lead["investigation_title"] == first.title


@pytest.mark.parametrize("ended", ["dismissed_at", "retired_at"])
async def test_a_finding_that_is_over_is_not_picked(shop, db, ended):
    await insights_service.scan_dataset(db, shop)
    found = await db.scalar(select(Insight))
    setattr(found, ended, datetime.now(UTC))
    await db.commit()
    assert (await _run(db, shop)).insight_id is None


async def test_a_second_click_follows_a_run_that_has_its_finding(client, shop, db, add, monkeypatch):
    async def later(investigation_id):
        pass

    monkeypatch.setattr(investigations, "run_investigation_impl", later)
    first = (await client.post("/api/investigations", json={"dataset_id": str(shop.id)})).json()
    await insights_service.scan_dataset(db, shop)
    row = await db.get(Investigation, uuid.UUID(first["id"]))
    row.insight_id = await db.scalar(select(Insight.id))
    await db.commit()
    assert (await client.post("/api/investigations", json={"dataset_id": str(shop.id)})).json()["id"] == first["id"]


# ── Queries, and who gets the Brief ───────────────────────────────────


async def test_every_figure_in_the_brief_has_its_query(client, shop, db):
    await insights_service.scan_dataset(db, shop)
    brief = (await client.get("/api/brief")).json()
    res = await query_service.run_sql(shop, brief["lead"]["sql"])
    assert res.rows[0] == pytest.approx([brief["lead"]["data"]["current"], brief["lead"]["data"]["baseline"]])
    row = await _run(db, shop)
    receipts = [e["sql"] for e in row.result["evidence"]]
    assert brief["lead"]["sql"] in receipts
    for m in brief["pulse"][0]["metrics"]:
        rows = {str(r[0])[:10]: r[1] for r in (await query_service.run_sql(shop, m["sql"])).rows}
        assert rows[LAST_WEEK.isoformat()] == pytest.approx(m["current"])
    assert brief["pulse"][0]["metrics"][0]["sql"] in receipts


async def test_the_brief_says_whether_it_is_sent(client, shop, db):
    async def delivered():
        return (await client.get("/api/brief")).json()["delivered"]

    assert await delivered() is False
    channel = DeliveryChannel(workspace_id=shop.workspace_id, kind="slack", label="s", config="c", cadence="daily", only_news=True, active=False)
    db.add(channel)
    await db.commit()
    assert await delivered() is False
    channel.active = True
    await db.commit()
    assert await delivered() is True


async def test_one_scan_has_one_moment_and_the_main_measure_first(shop, db, monkeypatch):
    def two(dataset, *args):
        return [Insight(dataset_id=shop.id, workspace_id=shop.workspace_id, kind="trend", severity="info", narrative=n,
                        evidence_data={}, delivered_via=[]) for n in ("first", "second", "third")]

    async def found(db, *args):
        return two(*args)

    monkeypatch.setattr(insights_service, "_look_for_changes", found)
    await insights_service.scan_dataset(db, shop)
    stories, _ = await brief_service.findings(db, shop.workspace_id, limit=5)
    assert [s["text"] for s in stories] == ["first", "second", "third"]


# ── Which thing the activity log is about ─────────────────────────────


async def test_the_log_says_which_one_it_was(client, shop, db, monkeypatch):
    async def later(investigation_id):
        pass

    monkeypatch.setattr(investigations, "run_investigation_impl", later)
    made = (await client.post("/api/investigations", json={"dataset_id": str(shop.id)})).json()
    assert (await client.patch(f"/api/sources/{shop.id}", json={"name": "Orders"})).status_code == 200
    events = {e["action"]: e for e in (await client.get("/api/audit")).json()["events"]}
    assert events["investigation.started"]["target_id"] == made["id"]  # known before the row was saved
    assert events["dataset.renamed"]["target_id"] == str(shop.id)


async def test_another_assistant_is_logged_with_the_name_of_the_dataset(client, shop, db, test_user):
    from app.api import mcp

    ws = await db.get(Workspace, shop.workspace_id)
    for given in (str(shop.id), str(uuid.uuid4()), "x" * 200):
        await mcp._call_tool({"name": "describe_dataset", "arguments": {"dataset_id": given}}, db, test_user, ws)
    events = (await db.scalars(select(AuditEvent).where(AuditEvent.action == "mcp.called").order_by(AuditEvent.created_at))).all()
    named, unknown, nonsense = (e.detail["dataset"] for e in events)
    assert named == shop.name and uuid.UUID(unknown) and nonsense == "x" * 80
