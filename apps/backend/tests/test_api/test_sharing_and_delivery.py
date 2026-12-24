"""Goals, privacy, file replacement, sharing and delivery, through the API."""
from __future__ import annotations

import hashlib
import hmac
import json
import uuid
from datetime import UTC, datetime, timedelta
from types import SimpleNamespace

import httpx
import pytest
import pytest_asyncio
from sqlalchemy import select

from app.config import settings
from app.models import DeliveryChannel, Insight, Investigation, ShareLink, User, Workspace
from app.services import delivery_service, insights_service
from app.services.investigation import service as investigations


@pytest.fixture
def queued(monkeypatch):
    """Record background analysis instead of running it."""
    from app.api import datasets

    calls = []

    async def fake(dataset_id):
        calls.append(dataset_id)

    monkeypatch.setattr(datasets, "run_eda_pipeline_impl", fake)
    return calls


# ── Goals ─────────────────────────────────────────────────────────────


async def test_goal_life(client, shop):
    options = (await client.get(f"/api/sources/{shop.id}/goals/options")).json()
    revenue = next(m for m in options["measures"] if m["key"] == "revenue")
    assert revenue["recent"]["month"] and len(revenue["recent"]["week"]) == 4
    body = {"dataset_id": str(shop.id), "metric": "revenue", "grain": "month", "target": 200000}
    goal = (await client.post("/api/goals", json=body)).json()
    assert goal["progress"]["metric_label"] == "Revenue"
    assert (await client.post("/api/goals", json=body)).status_code == 409
    changed = (await client.put(f"/api/goals/{goal['id']}", json={"target": 1})).json()
    assert changed["progress"]["status"] == "met"
    assert len((await client.get("/api/brief")).json()["goals"]) == 1
    assert (await client.delete(f"/api/goals/{goal['id']}")).status_code == 200
    assert (await client.get("/api/goals")).json() == []


@pytest.mark.parametrize("target", [0, -5, "1e400"])
async def test_nonsense_targets_are_refused(client, shop, target):
    body = {"dataset_id": str(shop.id), "metric": "revenue", "grain": "month", "target": target}
    assert (await client.post("/api/goals", json=body)).status_code == 422


# ── Privacy and replacing a file ──────────────────────────────────────


async def test_hiding_a_column_closes_questions_until_reanalysed(client, shop, queued):
    before = (await client.get(f"/api/sources/{shop.id}/ai-context")).json()
    assert "Gadget Pro" in before["context"]
    res = await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"product": True}})
    assert res.json()["hidden"] == ["product"] and queued == [str(shop.id)]
    after = (await client.get(f"/api/sources/{shop.id}/ai-context")).json()
    assert "Gadget Pro" not in after["context"] and '"product"' in after["context"]
    ask = await client.post("/api/queries/ai", json={"dataset_id": str(shop.id), "question": "hi"})
    assert ask.status_code == 409
    assert (await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"product": False}})).status_code == 409


async def test_unknown_column(client, shop, queued):
    res = await client.put(f"/api/sources/{shop.id}/privacy", json={"hidden": {"nope": True}})
    assert res.status_code == 400 and queued == []


async def test_replace_file(client, shop, queued, db):
    old = shop.file_path
    csv = b"order_date,region,revenue\n2026-01-01,West,5\n2026-01-02,East,6\n"
    res = await client.post(f"/api/sources/{shop.id}/replace", files={"file": ("new.csv", csv)})
    assert res.status_code == 202 and queued == [str(shop.id)]
    await db.refresh(shop)
    assert shop.file_path != old and shop.source_type == "csv" and shop.name == "Shop orders"


@pytest.mark.parametrize("body", [b"PAR1 this is not a parquet file PAR1", b""])
async def test_a_bad_file_changes_nothing(client, shop, queued, db, body):
    old = shop.file_path
    res = await client.post(f"/api/sources/{shop.id}/replace", files={"file": ("new.parquet", body)})
    assert res.status_code == 400 and queued == []
    await db.refresh(shop)
    assert shop.file_path == old and shop.eda_status == "done"


async def test_changes_endpoint(client, shop):
    loads = (await client.get(f"/api/sources/{shop.id}/changes")).json()
    assert loads == [{"loaded_at": loads[0]["loaded_at"], "rows": shop.row_count, "compared": False, "changes": []}]


# ── Sharing ───────────────────────────────────────────────────────────


@pytest_asyncio.fixture
async def finding(shop, db):
    row = Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
                        status="running", params={}, steps=[])
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)
    return row


async def test_share_and_stop(client, anon_client, finding, shop):
    url = f"/api/investigations/{finding.id}/share"
    assert (await client.get(url)).json() == {"shared": False}
    link = (await client.post(url, json={"days": 7})).json()
    slug = link["url"].rsplit("/", 1)[1]
    seen = (await anon_client.get(f"/s/{slug}")).json()
    assert seen["title"] == finding.title and seen["result"]["evidence"][0]["sql"]
    assert not any(str(x) in json.dumps(seen) for x in (shop.id, shop.workspace_id, shop.user_id, "example.com"))
    assert (await client.get(url)).json()["views"] == 1
    again = (await client.post(url, json={"include_receipts": False, "days": None})).json()
    assert (await anon_client.get(f"/s/{slug}")).status_code == 404  # the older link closed
    slug = again["url"].rsplit("/", 1)[1]
    assert "sql" not in (await anon_client.get(f"/s/{slug}")).json()["result"]["evidence"][0]
    await client.delete(url)
    assert (await anon_client.get(f"/s/{slug}")).status_code == 404


async def test_expired_link(client, anon_client, finding, db):
    link = (await client.post(f"/api/investigations/{finding.id}/share", json={})).json()
    row = await db.scalar(select(ShareLink))
    row.expires_at = datetime.now(UTC) - timedelta(seconds=1)
    await db.commit()
    assert (await anon_client.get(f"/s/{link['url'].rsplit('/', 1)[1]}")).status_code == 404


async def test_older_finding_with_a_newly_private_column_is_not_shared(client, finding, shop, db):
    shop.sensitive_columns = {"product": {"kind": "other", "source": "person", "hidden": True}}
    await db.commit()
    res = await client.post(f"/api/investigations/{finding.id}/share", json={})
    assert res.status_code == 409 and "marked private" in res.json()["detail"]


async def test_public_dashboard_refuses_private_columns(client, shop, db):
    sql = {"dataset_id": str(shop.id), "sql": "SELECT * FROM data LIMIT 2"}
    query = (await client.post("/api/queries/sql", json=sql)).json()["query_id"]
    board = (await client.post("/api/dashboards", json={"name": "B"})).json()["id"]
    await client.put(f"/api/dashboards/{board}", json={"layout_json": [{"type": "chart", "query_id": query}]})
    shop.sensitive_columns = {"product": {"kind": "other", "source": "person", "hidden": True}}
    await db.commit()
    assert (await client.post(f"/api/dashboards/{board}/share")).status_code == 409


# ── Delivery ──────────────────────────────────────────────────────────


@pytest.fixture
def outbox(monkeypatch):
    """Catch every outgoing request. Nothing leaves the machine."""
    sent = []

    status = [200]

    def catch(request):
        sent.append((str(request.url), request.headers, request.content))
        return httpx.Response(status[0])

    monkeypatch.setattr(
        delivery_service.net, "public_client",
        lambda *, timeout: httpx.AsyncClient(transport=httpx.MockTransport(catch), timeout=timeout), raising=False,
    )

    async def public(url):
        return None

    monkeypatch.setattr(delivery_service, "ensure_public_url", public)
    return SimpleNamespace(sent=sent, status=status)


SLACK = "https://hooks.slack.com/services/T0/B0/secretpart"


async def test_slack_channel_hides_its_address(client, shop, outbox, db):
    made = (await client.post("/api/delivery", json={"kind": "slack", "url": SLACK})).json()
    listed = (await client.get("/api/delivery")).text + (await client.get("/api/audit")).text + json.dumps(made)
    assert "secretpart" not in listed
    assert "secretpart" not in (await db.scalar(select(DeliveryChannel))).config


@pytest.mark.parametrize(("kind", "url"), [
    ("slack", "https://evil.example/hooks.slack.com"), ("slack", "http://hooks.slack.com/services/x"),
    ("webhook", "http://example.com/hook"), ("webhook", "ftp://example.com"), ("webhook", ""),
])
async def test_bad_addresses(client, shop, kind, url):
    assert (await client.post("/api/delivery", json={"kind": kind, "url": url})).status_code == 400


async def test_webhooks_cannot_reach_inside(client, shop, monkeypatch):
    monkeypatch.setattr(settings, "ALLOW_PRIVATE_HOSTS", False)
    for url in ("https://127.0.0.1/x", "https://169.254.169.254/latest", "https://localhost/x", "https://10.0.0.8/x"):
        assert (await client.post("/api/delivery", json={"kind": "webhook", "url": url})).status_code == 400


async def test_webhook_is_signed(client, shop, outbox):
    made = (await client.post("/api/delivery", json={"kind": "webhook", "url": "https://example.com/hook"})).json()
    assert (await client.post(f"/api/delivery/{made['id']}/test")).status_code == 200
    _, headers, body = outbox.sent[0]
    stamp, signature = (part.split("=", 1)[1] for part in headers["X-InsightFlow-Signature"].split(","))
    want = hmac.new(made["secret"].encode(), f"{stamp}.".encode() + body, hashlib.sha256).hexdigest()
    assert signature == want and json.loads(body)["test"] is True


async def test_sends_once_and_only_news(client, shop, outbox, db):
    await insights_service.scan_dataset(db, shop)
    await client.post("/api/delivery", json={"kind": "slack", "url": SLACK, "cadence": "daily"})
    channel = await db.scalar(select(DeliveryChannel))
    ws = await db.get(Workspace, shop.workspace_id)
    assert await delivery_service.deliver(db, channel, ws) == "sent"
    assert "West / Gadget Pro" in outbox.sent[0][2].decode()
    assert await delivery_service.deliver(db, channel, ws) is None  # the schedule fired twice

    channel.last_checked_at = datetime.now(UTC) - timedelta(days=1)
    assert await delivery_service.deliver(db, channel, ws) == "nothing_new"
    assert len(outbox.sent) == 1

    db.add(Insight(dataset_id=shop.id, workspace_id=ws.id, kind="anomaly", severity="info", narrative="A <new> thing & more",
                   evidence_data={}, delivered_via=[], fingerprint=uuid.uuid4().hex,
                   created_at=datetime.now(UTC) + timedelta(seconds=5)))
    channel.last_checked_at = datetime.now(UTC) - timedelta(days=1)
    await db.commit()
    assert await delivery_service.deliver(db, channel, ws) == "sent"
    body = outbox.sent[1][2].decode()
    assert "A &lt;new&gt; thing &amp; more" in body and "Gadget Pro" not in body


async def test_failure_is_shown_and_does_not_count_as_sent(client, shop, outbox, db):
    await client.post("/api/delivery", json={"kind": "slack", "url": SLACK, "only_news": False})
    channel = await db.scalar(select(DeliveryChannel))
    outbox.status[0] = 500
    assert await delivery_service.deliver(db, channel, await db.get(Workspace, shop.workspace_id)) == "delivery_failed"
    listed = (await client.get("/api/delivery")).json()["channels"][0]
    assert listed["last_error"] == "Slack answered with status 500. The next try is in about an hour."
    assert listed["last_sent_at"] is None and listed["last_checked_at"] is None and listed["active"]


async def test_a_failed_send_is_tried_again_and_then_paused(client, shop, outbox, db):
    made = (await client.post("/api/delivery", json={"kind": "slack", "url": SLACK, "only_news": False})).json()
    channel = await db.scalar(select(DeliveryChannel))
    ws = await db.get(Workspace, shop.workspace_id)

    def earlier(hours):
        config = delivery_service._settings(channel)
        at = datetime.fromisoformat(config["failed"]["at"]) - timedelta(hours=hours)
        config["failed"]["at"] = at.isoformat()
        channel.config = delivery_service.encrypt(json.dumps(config))

    outbox.status[0] = 500
    assert await delivery_service.deliver(db, channel, ws) == "delivery_failed"
    assert await delivery_service.deliver(db, channel, ws) is None and len(outbox.sent) == 1  # not at once
    earlier(1)
    outbox.status[0] = 200
    assert await delivery_service.deliver(db, channel, ws) == "sent"  # the next hour, not the next day
    assert channel.last_error is None and "failed" not in delivery_service._settings(channel)

    outbox.status[0] = 404
    channel.last_checked_at = datetime.now(UTC) - timedelta(days=1)
    for _ in range(delivery_service.MAX_TRIES):
        assert await delivery_service.deliver(db, channel, ws) == "delivery_failed"
        earlier(24)
    assert channel.active is False
    assert "may have been removed" in channel.last_error and "it is paused" in channel.last_error

    on = (await client.put(f"/api/delivery/{made['id']}", json={"active": True})).json()
    assert on["active"] and on["last_error"] is None
    await db.refresh(channel)
    assert "failed" not in delivery_service._settings(channel)


async def test_the_hourly_job_only_retries_and_a_slow_receiver_holds_nobody_up(client, shop, outbox, db, test_engine, monkeypatch):
    import asyncio

    from sqlalchemy.ext.asyncio import async_sessionmaker

    from app.database import session

    monkeypatch.setattr(session, "AsyncSessionLocal", async_sessionmaker(bind=test_engine, expire_on_commit=False))
    for name in ("slow", "quick"):
        body = {"kind": "webhook", "url": f"https://{name}.example.com/hook", "only_news": False}
        assert (await client.post("/api/delivery", json=body)).status_code == 201
    assert await delivery_service.deliver_due("hourly") == {"sent": 0, "nothing_new": 0, "delivery_failed": 0}

    order, release = [], asyncio.Event()

    async def send(db, channel, message, *, test=False):
        if channel.label.startswith("slow"):
            await asyncio.wait_for(release.wait(), 5)
            order.append("slow")
            raise delivery_service.DeliveryFailed("The webhook did not answer in time.")
        order.append("quick")
        release.set()

    monkeypatch.setattr(delivery_service, "send", send)
    assert await delivery_service.deliver_due("daily") == {"sent": 1, "nothing_new": 0, "delivery_failed": 1}
    assert order == ["quick", "slow"]
    monkeypatch.setattr(delivery_service, "_pause_before", lambda tries: 0)
    assert await delivery_service.deliver_due("hourly") == {"sent": 0, "nothing_new": 0, "delivery_failed": 1}
    assert order == ["quick", "slow", "slow"]


async def test_new_findings_are_sent_even_when_old_ones_fill_the_brief(client, shop, outbox, db):
    def finding(text, severity, days):
        return Insight(dataset_id=shop.id, workspace_id=shop.workspace_id, kind="anomaly", severity=severity,
                       narrative=text, evidence_data={}, delivered_via=[], fingerprint=uuid.uuid4().hex,
                       created_at=datetime.now(UTC) - timedelta(days=days))

    await client.post("/api/delivery", json={"kind": "slack", "url": SLACK})
    channel = await db.scalar(select(DeliveryChannel))
    ws = await db.get(Workspace, shop.workspace_id)
    channel.last_sent_at = channel.last_checked_at = datetime.now(UTC) - timedelta(days=2)
    db.add_all([finding(f"Old problem {i}", "critical", 5) for i in range(9)])
    db.add_all([finding(f"New note {i:02}", "info", 1) for i in range(12)])
    await db.commit()
    message = await delivery_service.compose(db, ws, channel.last_sent_at, only_new=True)
    assert message["new"] == 12 and message["more"] == 2 and len(message["findings"]) == 10
    assert await delivery_service.deliver(db, channel, ws) == "sent"
    said = outbox.sent[0][2].decode()
    assert "New note" in said and "Old problem" not in said and "2 more new findings" in said


async def test_a_test_that_fails_says_why(client, shop, outbox):
    made = (await client.post("/api/delivery", json={"kind": "slack", "url": SLACK})).json()
    outbox.status[0] = 410
    res = await client.post(f"/api/delivery/{made['id']}/test")
    assert res.status_code == 400 and "may have been removed" in res.json()["detail"]


async def test_email_goes_only_to_members_with_a_confirmed_address(client, shop, outbox, test_user, monkeypatch, db):
    body = {"kind": "email", "user_ids": [str(test_user.id)]}
    assert (await client.post("/api/delivery", json=body)).status_code == 400  # not set up
    monkeypatch.setattr(settings, "RESEND_API_KEY", "re_test")
    monkeypatch.setattr(settings, "EMAIL_FROM", "brief@example.com")
    assert (await client.post("/api/delivery", json={**body, "user_ids": [str(uuid.uuid4())]})).status_code == 400
    # Anyone can register an address that is not theirs, and must not have the figures sent to it.
    refused = await client.post("/api/delivery", json=body)
    assert refused.status_code == 400 and "Test User has not confirmed" in refused.json()["detail"]
    person = await db.get(User, test_user.id)
    person.email_verified_at = datetime.now(UTC)
    await db.commit()
    made = (await client.post("/api/delivery", json=body)).json()
    assert (await client.post(f"/api/delivery/{made['id']}/test")).status_code == 200
    url, _, content = outbox.sent[0]
    assert url == "https://api.resend.com/emails/batch" and [m["to"] for m in json.loads(content)] == [[test_user.email]]
    person.email_verified_at = None  # a delivery from before this was asked for
    await db.commit()
    res = await client.post(f"/api/delivery/{made['id']}/test")
    assert res.status_code == 400 and "confirmed" in res.json()["detail"] and len(outbox.sent) == 1
    person.password = None  # opened through Google, which vouches for the address
    await db.commit()
    assert (await client.post(f"/api/delivery/{made['id']}/test")).status_code == 200


async def test_preview(client, shop, db):
    await insights_service.scan_dataset(db, shop)
    seen = (await client.get("/api/delivery/preview")).json()
    assert seen["subject"].startswith("Revenue fell 16.3%") and "Gadget Pro" in seen["text"]
    assert "Every figure comes from a query" in seen["text"]


async def test_old_local_database_gets_new_columns(tmp_path):
    from sqlalchemy import create_engine, inspect, text

    from app.main import _add_new_columns
    from app.models import Base

    engine = create_engine(f"sqlite:///{(tmp_path / 'old.db').as_posix()}")
    with engine.begin() as conn:
        Base.metadata.create_all(conn)
        conn.execute(text("ALTER TABLE datasets DROP COLUMN sensitive_columns"))
    with engine.begin() as conn:
        _add_new_columns(conn, Base.metadata)
    assert "sensitive_columns" in [c["name"] for c in inspect(engine).get_columns("datasets")]
    engine.dispose()


@pytest.mark.parametrize(("cadence", "outage_hours", "next_run_hours"), [("daily", 12, 24), ("weekly", 40, 7 * 24)])
async def test_a_late_send_does_not_cost_the_next_one(client, shop, outbox, db, monkeypatch, cadence, outage_hours, next_run_hours):
    """The receiver was down for a while. What was due next still goes out on its own day."""
    began = datetime(2026, 12, 21, 2, 5, tzinfo=UTC)

    class Clock(datetime):
        at = began

        @classmethod
        def now(cls, tz=None):
            return cls.at

    monkeypatch.setattr(delivery_service, "datetime", Clock)
    await client.post("/api/delivery", json={"kind": "slack", "url": SLACK, "only_news": False, "cadence": cadence})
    channel = await db.scalar(select(DeliveryChannel))
    ws = await db.get(Workspace, shop.workspace_id)
    sent = []
    for hour in range(next_run_hours + 1):
        Clock.at = began + timedelta(hours=hour)
        outbox.status[0] = 500 if hour < outage_hours else 200
        # The scheduled job at the start and at the end. In between, the hourly one looks at what failed.
        if (hour in (0, next_run_hours) or channel.last_error) and await delivery_service.deliver(db, channel, ws) == "sent":
            sent.append(hour)
    assert len(sent) == 2 and sent[0] >= outage_hours and sent[1] == next_run_hours


async def test_a_shared_investigation_keeps_the_date_of_its_data(client, anon_client, load, finding, shop):
    from tests.data.shop import shop_frame

    loaded = shop.last_refreshed.replace(tzinfo=UTC).isoformat()
    finding.result = {**finding.result, "story": {**finding.result["story"], "rejected_draft": ["41% is not in the evidence"]}}
    link = (await client.post(f"/api/investigations/{finding.id}/share", json={})).json()
    slug = link["url"].rsplit("/", 1)[1]
    await load(shop_frame(extra_days=6), into=shop)  # also saves the draft above
    seen = (await anon_client.get(f"/s/{slug}")).json()
    assert datetime.fromisoformat(seen["data_loaded_at"]) == datetime.fromisoformat(loaded)
    assert "rejected_draft" not in seen["result"]["story"] and seen["result"]["story"]["headline"]


async def test_data_loaded_again_half_way_has_no_single_date(shop, db, monkeypatch):
    from app.services.investigation.engine import Investigator

    real = Investigator.investigate

    async def investigate(self, *args):
        result = await real(self, *args)
        shop.last_refreshed = datetime.now(UTC)
        return result

    monkeypatch.setattr(Investigator, "investigate", investigate)
    row = Investigation(workspace_id=shop.workspace_id, dataset_id=shop.id, user_id=shop.user_id, title="t",
                        status="running", params={}, steps=[])
    db.add(row)
    await db.commit()
    await investigations.run_investigation(db, row)
    assert row.status == "done" and row.result["data_loaded_at"] is None
