"""Send the Brief to people instead of waiting for them to open it.

Three ways out: email to members of the workspace, a Slack incoming webhook, or a signed
POST to any HTTPS address. By default nothing is sent when nothing is new, because a
message that usually says nothing stops being read.
"""
from __future__ import annotations

import asyncio
import hashlib
import hmac
import html
import json
import logging
import secrets
import time
import uuid
from datetime import UTC, datetime, timedelta
from typing import Any
from urllib.parse import urlsplit

import httpx
from sqlalchemy import or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.sharing import DeliveryChannel
from app.models.user import User, Workspace, WorkspaceMember
from app.services import brief_service
from app.services.auth_service import address_confirmed
from app.services.profile import format_value
from app.utils import net
from app.utils.encryption import decrypt, encrypt
from app.utils.net import BlockedHost, ensure_public_url

logger = logging.getLogger(__name__)

CADENCES = {"daily": timedelta(hours=20), "weekly": timedelta(days=6)}  # shortest gap between two sends
MAX_FINDINGS = 10  # in one message
MAX_TRIES = 8  # in a row, about three days with the pauses below. Then it is paused.
_SEND_SECONDS = 15
_AT_ONCE = 4
_STATUS = {
    "on_track": "On track", "close": "Could go either way", "behind": "Behind", "met": "Reached", "missed": "Missed",
    "likely": "Probably on track", "unlikely": "Probably behind", "waiting": "Too early to say",
}


class DeliveryFailed(Exception):
    """The message is safe to show."""

    def __init__(self, message: str, status: int | None = None) -> None:
        super().__init__(message)
        self.status = status


def email_ready() -> bool:
    return bool(settings.RESEND_API_KEY and settings.EMAIL_FROM)


# ── What to say ───────────────────────────────────────────────────────


def _aware(value: datetime | None) -> datetime | None:
    return value.replace(tzinfo=UTC) if value and not value.tzinfo else value


async def compose(
    db: AsyncSession, workspace: Workspace, since: datetime | None = None, *, only_new: bool = False
) -> dict[str, Any]:
    """The Brief as plain data. `new` counts findings made after `since`."""
    brief = await brief_service.build_brief(db, workspace.id)
    base = settings.FRONTEND_URL.rstrip("/")
    shown = ([brief["lead"]] if brief["lead"] else []) + brief["stories"]
    if since is None:  # nothing was sent before, so all of it is new
        fresh, new = shown, len(shown) + brief["more_findings"]
    else:
        # Asked for directly: the Brief shows seven findings, and a new one need not be among them.
        fresh, new = await brief_service.findings(db, workspace.id, limit=MAX_FINDINGS, since=_aware(since))
    listed = {s["id"] for s in fresh}
    older = [] if only_new else [s for s in shown if s["id"] not in listed]
    findings = [
        {
            "text": s["text"], "dataset": s["dataset_name"], "severity": s["severity"], "kind": s["kind"],
            "new": s["id"] in listed,
            "url": f"{base}/investigations/{s['investigation_id']}" if s["investigation_id"]
            else f"{base}/datasets/{s['dataset_id']}",
        }
        for s in (fresh + older)[:MAX_FINDINGS]
    ]
    goals = []
    for g in brief["goals"]:
        p = g["progress"] or {}
        if p.get("status") in _STATUS:
            goals.append({
                "name": f"{p['metric_label']}, {p['period']['label']}", "dataset": g["dataset_name"],
                "status": _STATUS[p["status"]], "note": p["note"],
                "so_far": format_value(p["so_far"], p["format"], p["currency"]),
                "target": format_value(g["target"], p["format"], p["currency"]),
            })
    problems = [f"{a['dataset_name']}: {a['text']}" for a in brief["attention"] if a["kind"] == "failed"]
    problems += [f"{s['name']}: {s['error']} Its figures are from the last load that worked." for s in brief["sources"]]
    return {
        "workspace": workspace.name, "generated_at": brief["generated_at"], "new": new,
        "findings": findings, "more": new - len(fresh), "goals": goals, "problems": problems,
        "url": f"{base}/dashboard",
    }


def _more(message: dict[str, Any]) -> str:
    n = message["more"]
    return f"There {'is 1 more new finding' if n == 1 else f'are {n} more new findings'} in the Brief." if n else ""


def subject(message: dict[str, Any]) -> str:
    if not message["findings"]:
        return "Your Brief: nothing moved more than usual"
    first = message["findings"][0]["text"].split(". ")[0].rstrip(".")
    return first if len(first) <= 120 else first[:117].rsplit(" ", 1)[0] + "..."


def as_text(message: dict[str, Any]) -> str:
    lines = [f"The Brief for {message['workspace']}", ""]
    lines += [f"- {f['text']} ({f['dataset']})\n  {f['url']}" for f in message["findings"]] or ["Nothing moved more than usual."]
    if _more(message):
        lines += ["", _more(message)]
    if message["goals"]:
        lines += ["", "Goals"] + [
            f"- {g['name']}: {g['so_far']} of {g['target']}. {g['status']}. {g['note']}" for g in message["goals"]
        ]
    if message["problems"]:
        lines += ["", "Needs attention"] + [f"- {p}" for p in message["problems"]]
    return "\n".join([*lines, "", f"Every figure comes from a query you can read: {message['url']}"])


def as_html(message: dict[str, Any]) -> str:
    e = html.escape
    body = "font-family:Helvetica,Arial,sans-serif;color:#0A0A0A;font-size:16px;line-height:1.5"
    rows = "".join(
        f'<tr><td style="padding:16px 0;border-top:1px solid #0A0A0A">{e(f["text"])}'
        f'<br><a href="{e(f["url"])}" style="color:#A82C18;font-size:14px">See the evidence</a>'
        f'<span style="color:#605A4D;font-size:14px"> from {e(f["dataset"])}</span></td></tr>'
        for f in message["findings"]
    ) or '<tr><td style="padding:16px 0">Nothing moved more than usual.</td></tr>'
    if _more(message):
        rows += f'<tr><td style="padding:16px 0;border-top:1px solid #0A0A0A">{_more(message)}</td></tr>'
    goals = "".join(
        f'<tr><td style="padding:12px 0;border-top:1px solid #CFC9BC"><b>{e(g["name"])}</b>: {e(g["so_far"])} of '
        f'{e(g["target"])}. {e(g["status"])}.<br><span style="color:#605A4D;font-size:14px">{e(g["note"])}</span></td></tr>'
        for g in message["goals"]
    )
    problems = "".join(f"<li>{e(p)}</li>" for p in message["problems"])
    return (
        f'<div style="background:#FAF7F2;padding:32px 16px"><table role="presentation" align="center" width="100%" '
        f'style="max-width:600px;{body}"><tr><td><h1 style="font-size:28px;margin:0 0 20px">The Brief for '
        f'{e(message["workspace"])}</h1></td></tr>{rows}'
        + (f'<tr><td><h2 style="font-size:20px;margin:28px 0 8px">Goals</h2></td></tr>{goals}' if goals else "")
        + (f'<tr><td><h2 style="font-size:20px;margin:28px 0 8px">Needs attention</h2><ul>{problems}</ul></td></tr>' if problems else "")
        + f'<tr><td style="padding-top:28px"><a href="{e(message["url"])}" style="background:#0A0A0A;color:#FFFEFB;'
        'padding:12px 20px;text-decoration:none;display:inline-block">Open the Brief</a>'
        '<p style="color:#605A4D;font-size:13px">You get this because an admin of the workspace added you to its '
        "deliveries. Ask them to stop it.</p></td></tr></table></div>"
    )


def as_slack(message: dict[str, Any]) -> dict[str, Any]:
    def esc(text: str) -> str:
        return text.replace("&", "&amp;").replace("<", "&lt;").replace(">", "&gt;")

    def section(text: str) -> dict[str, Any]:
        return {"type": "section", "text": {"type": "mrkdwn", "text": text[:2900]}}

    blocks: list[dict[str, Any]] = [section(f"*The Brief for {esc(message['workspace'])}*")]
    blocks += [section(f"{esc(f['text'])}\n<{f['url']}|See the evidence> from {esc(f['dataset'])}") for f in message["findings"]]
    if not message["findings"]:
        blocks.append(section("Nothing moved more than usual."))
    if _more(message):
        blocks.append(section(_more(message)))
    if message["goals"]:
        blocks.append({"type": "divider"})
        blocks += [
            section(f"*{esc(g['name'])}*: {esc(g['so_far'])} of {esc(g['target'])}. {g['status']}.\n{esc(g['note'])}")
            for g in message["goals"][:10]
        ]
    blocks += [section(f"Needs attention: {esc(p)}") for p in message["problems"][:5]]
    blocks.append(section(f"<{message['url']}|Open the Brief>"))
    return {"text": esc(subject(message)), "blocks": blocks[:50]}


# ── Sending ───────────────────────────────────────────────────────────


async def check_address(kind: str, url: str) -> str:
    """Validate a Slack or webhook address, and again right before each send."""
    parts = urlsplit(url.strip())
    if kind == "slack" and (parts.scheme != "https" or parts.hostname != "hooks.slack.com"):
        raise DeliveryFailed("That is not a Slack incoming webhook. It should start with https://hooks.slack.com/.")
    if kind == "webhook" and parts.scheme != "https" and not settings.ALLOW_PRIVATE_HOSTS:
        raise DeliveryFailed("Use an https address, so the figures are encrypted on the way.")
    try:
        await ensure_public_url(url.strip())
    except (BlockedHost, ValueError) as exc:
        raise DeliveryFailed(str(exc)) from exc
    return url.strip()


async def _post(url: str, *, content: bytes, headers: dict[str, str], who: str) -> None:
    headers = {"Content-Type": "application/json", **headers}
    try:
        # Streamed, so the answer is never read: nothing here needs it, and it could be any size.
        async with (
            asyncio.timeout(_SEND_SECONDS), net.public_client(timeout=10) as client,
            client.stream("POST", url, content=content, headers=headers) as res,
        ):
            status = res.status_code
    except BlockedHost as exc:
        raise DeliveryFailed(str(exc)) from exc
    except (TimeoutError, httpx.TimeoutException) as exc:
        raise DeliveryFailed(f"{who} did not answer in time.") from exc
    except (httpx.HTTPError, httpx.InvalidURL) as exc:
        raise DeliveryFailed(f"{who} could not be reached.") from exc
    if status >= 300:
        raise DeliveryFailed(f"{who} answered with status {status}.", status)


def sign(secret: str, timestamp: int, body: bytes) -> str:
    return hmac.new(secret.encode(), f"{timestamp}.".encode() + body, hashlib.sha256).hexdigest()


async def recipients(db: AsyncSession, workspace_id: uuid.UUID, user_ids: list[str]) -> list[User]:
    """Only people who are in the workspace right now. Leaving it ends the emails.

    Not all of them may be written to: see `address_confirmed`. Anyone can register an address
    that is not theirs, and its owner never asked for these figures.
    """
    wanted = [uuid.UUID(u) for u in user_ids]
    rows = await db.execute(
        select(User).join(WorkspaceMember, WorkspaceMember.user_id == User.id)
        .where(WorkspaceMember.workspace_id == workspace_id, User.id.in_(wanted)).order_by(User.name)
    )
    return list(rows.scalars())


_CONFIRM = "Signing in with Google once, or a new password through the Forgot password link, confirms it."


def _settings(channel: DeliveryChannel) -> dict[str, Any]:
    try:
        return json.loads(decrypt(channel.config))
    except ValueError as exc:
        raise DeliveryFailed("Its address can no longer be read on this server. Remove this delivery and add it again.") from exc


async def send(db: AsyncSession, channel: DeliveryChannel, message: dict[str, Any], *, test: bool = False) -> None:
    config = _settings(channel)
    if channel.kind == "email":
        if not email_ready():
            raise DeliveryFailed("Email is not set up on this server.")
        people = await recipients(db, channel.workspace_id, config["user_ids"])
        if not people:
            raise DeliveryFailed("Nobody on this delivery is in the workspace any more.")
        people = [p for p in people if address_confirmed(p)]
        if not people:
            raise DeliveryFailed(f"Nobody on this delivery has a confirmed address. {_CONFIRM}")
        mail = {
            "from": settings.EMAIL_FROM, "subject": ("Test: " if test else "") + subject(message),
            "html": as_html(message), "text": as_text(message),
        }
        try:
            # One email each, so addresses are not shown to the others. One request for all of them, so
            # either everybody gets it or nobody does, and a second try cannot reach anyone twice.
            await _post(
                "https://api.resend.com/emails/batch", who="The email service",
                headers={"Authorization": f"Bearer {settings.RESEND_API_KEY}"},
                content=json.dumps([{**mail, "to": [person.email]} for person in people]).encode(),
            )
        except DeliveryFailed as exc:
            if exc.status == 422:
                raise DeliveryFailed("The email service refused one of the addresses. Add this delivery again without it.") from exc
            raise
        return
    url = await check_address(channel.kind, config["url"])
    if channel.kind == "slack":
        body, headers, who = json.dumps(as_slack(message)).encode(), {}, "Slack"
    else:
        body, now, who = json.dumps({"type": "brief", "test": test, **message}).encode(), int(time.time()), "The webhook"
        headers = {"X-InsightFlow-Signature": f"t={now},v1={sign(config['secret'], now, body)}"}
    try:
        await _post(url, content=body, headers=headers, who=who)
    except DeliveryFailed as exc:
        if exc.status in (404, 410):
            raise DeliveryFailed(f"{exc} That address may have been removed. If so, add this delivery again with a new one.") from exc
        raise


async def build_channel(
    db: AsyncSession, workspace: Workspace, user: User, *, kind: str, cadence: str, only_news: bool,
    url: str | None, user_ids: list[str],
) -> tuple[DeliveryChannel, str | None]:
    """Returns the channel, and the signing secret of a webhook, which is shown once."""
    secret = None
    if kind == "email":
        if not email_ready():
            raise DeliveryFailed("Email is not set up on this server. It needs RESEND_API_KEY and EMAIL_FROM.")
        people = await recipients(db, workspace.id, user_ids)
        if not people:
            raise DeliveryFailed("Choose at least one person in this workspace.")
        if waiting := [p.name for p in people if not address_confirmed(p)]:
            who = f"{waiting[0]} has" if len(waiting) == 1 else f"{', '.join(waiting[:-1])} and {waiting[-1]} have"
            raise DeliveryFailed(f"{who} not confirmed their address yet. {_CONFIRM}")
        config: dict[str, Any] = {"user_ids": [str(p.id) for p in people]}
        label = ", ".join(p.name for p in people)
    else:
        address = await check_address(kind, url or "")
        config = {"url": address}
        label = "Slack channel" if kind == "slack" else urlsplit(address).hostname or "Webhook"
        if kind == "webhook":
            secret = config["secret"] = f"whsec_{secrets.token_urlsafe(24)}"
    return DeliveryChannel(
        workspace_id=workspace.id, created_by=user.id, kind=kind, label=label[:255],
        config=encrypt(json.dumps(config)), cadence=cadence, only_news=only_news, active=True,
    ), secret


async def deliver_due(cadence: str) -> dict[str, int]:
    """Send to every channel on this schedule, and try again where the last send failed.

    The hourly job sends nothing of its own: it is there for those second tries.
    """
    from app.database.session import AsyncSessionLocal

    counts = {"sent": 0, "nothing_new": 0, "delivery_failed": 0}
    async with AsyncSessionLocal() as db:
        ids = list((await db.execute(
            select(DeliveryChannel.id).where(
                DeliveryChannel.active.is_(True),
                or_(DeliveryChannel.cadence == cadence, DeliveryChannel.last_error.is_not(None)),
            )
        )).scalars())
    room = asyncio.Semaphore(_AT_ONCE)

    async def one(channel_id: uuid.UUID) -> None:
        async with room, AsyncSessionLocal() as db:
            channel = await db.get(DeliveryChannel, channel_id)
            workspace = await db.get(Workspace, channel.workspace_id) if channel else None
            outcome = await deliver(db, channel, workspace) if channel and workspace else None
            if outcome:
                counts[outcome] += 1

    # Side by side, so a receiver that takes its time does not hold up the others.
    for result in await asyncio.gather(*[one(i) for i in ids], return_exceptions=True):
        if isinstance(result, Exception):
            logger.error("A delivery could not be recorded", exc_info=result)
    return counts


def clear_failure(channel: DeliveryChannel) -> None:
    """Forget earlier failures: it worked, or its owner turned it on again."""
    channel.last_error = None
    config = _settings(channel)
    if config.pop("failed", None):
        channel.config = encrypt(json.dumps(config))


def _pause_before(tries: int) -> int:
    """Hours to wait after this many failures: 1, 2, 4, 8, 16, then a day each time."""
    return min(2 ** (tries - 1), 24)


def _due(channel: DeliveryChannel, failed: dict[str, Any] | None, now: datetime) -> bool:
    if failed:
        # A little early, because the hourly job does not start on the second.
        wait = timedelta(hours=_pause_before(failed["times"])) - timedelta(minutes=10)
        return now - datetime.fromisoformat(failed["at"]) >= wait
    checked = _aware(channel.last_checked_at)
    return checked is None or now - checked >= CADENCES[channel.cadence]


_sending: set[uuid.UUID] = set()


async def deliver(db: AsyncSession, channel: DeliveryChannel, workspace: Workspace) -> str | None:
    """Send now if it is due. None means it was not, or another job is sending it already."""
    if channel.id in _sending:
        return None
    _sending.add(channel.id)
    try:
        return await _deliver(db, channel, workspace)
    finally:
        _sending.discard(channel.id)


async def _deliver(db: AsyncSession, channel: DeliveryChannel, workspace: Workspace) -> str | None:
    now = datetime.now(UTC)
    try:
        config = _settings(channel)
    except DeliveryFailed as exc:
        channel.active, channel.last_error = False, str(exc)
        await db.commit()
        return "delivery_failed"
    failed = config.get("failed")
    if not _due(channel, failed, now):
        return None
    try:
        message = await compose(db, workspace, channel.last_sent_at, only_new=channel.only_news)
        quiet = channel.only_news and not message["new"]
        if not quiet:
            await send(db, channel, message)
    except DeliveryFailed as exc:
        reason = str(exc)
    except Exception:
        logger.exception("Delivery %s failed", channel.id)
        await db.rollback()
        await db.refresh(channel)
        reason = "Something went wrong on our side."
    else:
        # Saved only now. Had it been saved before a send that failed, the next try would be tomorrow.
        # After failures it is when the send was due, or a late one would cost the next day's or week's.
        channel.last_checked_at = datetime.fromisoformat(failed.get("since", failed["at"])) if failed else now
        if not quiet:
            channel.last_sent_at = now
        clear_failure(channel)
        await db.commit()
        return "nothing_new" if quiet else "sent"

    tries = (failed or {}).get("times", 0) + 1
    # Kept with the settings: it is only read here, and it goes when a send works.
    at = now.isoformat()
    since = (failed or {}).get("since", at)
    channel.config = encrypt(json.dumps({**config, "failed": {"times": tries, "at": at, "since": since}}))
    if tries >= MAX_TRIES:
        channel.active = False
        note = f"It failed {tries} times in a row, so it is paused. Turn it on again when that is fixed."
    else:
        hours = _pause_before(tries)
        note = f"The next try is in about {'an hour' if hours == 1 else 'a day' if hours == 24 else f'{hours} hours'}."
    channel.last_error = f"{reason[:400]} {note}"
    await db.commit()
    return "delivery_failed"
