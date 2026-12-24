"""The activity log: who did what, and when.

`record` only adds the event to the session. The caller's commit saves the action
and its record together, so one cannot exist without the other.
"""
from __future__ import annotations

import csv
import io
import uuid
from datetime import UTC, datetime
from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.team import AuditEvent
from app.models.user import User

_TIED = 1000  # far more than one request ever records

# What each action is called on the page. Anything recorded must be listed here.
ACTIONS = {
    "auth.sign_in": "Signed in",
    "auth.password_changed": "Changed their password",
    "auth.password_reset": "Set a new password from an emailed link",
    "auth.password_removed": "Confirmed their address, which ended the old password and everything set up with it",
    "dataset.added": "Added a dataset",
    "dataset.renamed": "Renamed a dataset",
    "dataset.replaced": "Uploaded a newer file",
    "dataset.reloaded": "Reloaded a dataset",
    "dataset.deleted": "Deleted a dataset",
    "dataset.rules_changed": "Changed the house rules",
    "dataset.privacy_changed": "Changed what the AI may see",
    "dataset.schedule_changed": "Changed how often a dataset is checked",
    "metric.created": "Added a definition",
    "metric.updated": "Changed a definition",
    "metric.deleted": "Deleted a definition",
    "metric.redrafted": "Drafted the definitions again",
    "query.asked": "Asked a question",
    "query.sql": "Ran SQL",
    "query.verified": "Verified an answer",
    "query.unverified": "Took back a verified answer",
    "investigation.started": "Started an investigation",
    "investigation.outcome": "Wrote down what an investigation turned out to be",
    "investigation.outcome_removed": "Removed what an investigation turned out to be",
    "investigation.deleted": "Deleted an investigation",
    "investigation.shared": "Shared an investigation publicly",
    "investigation.unshared": "Stopped sharing an investigation",
    "document.checked": "Checked a document",
    "document.deleted": "Deleted a document check",
    "dashboard.shared": "Shared a dashboard publicly",
    "dashboard.unshared": "Stopped sharing a dashboard",
    "dashboard.deleted": "Deleted a dashboard",
    "report.created": "Made a PDF",
    "report.downloaded": "Downloaded a PDF",
    "goal.created": "Set a goal",
    "goal.updated": "Changed a goal",
    "goal.deleted": "Deleted a goal",
    "delivery.added": "Added a delivery",
    "delivery.changed": "Changed a delivery",
    "delivery.removed": "Removed a delivery",
    "delivery.tested": "Sent a test delivery",
    "team.invited": "Invited someone",
    "team.invite_cancelled": "Cancelled an invite",
    "team.joined": "Joined the workspace",
    "team.role_changed": "Changed a role",
    "team.removed": "Removed someone",
    "team.left": "Left the workspace",
    "workspace.renamed": "Renamed the workspace",
    "key.created": "Created an API key",
    "key.revoked": "Revoked an API key",
    "audit.exported": "Exported the activity log",
    "mcp.called": "Used a tool from another assistant",
}


def record(
    db: AsyncSession,
    workspace_id: uuid.UUID,
    user: User,
    action: str,
    target: str | None = None,
    *,
    thing: Any = None,
    via: str = "web",
    **detail: Any,
) -> None:
    """`target` is what people call it. `thing` is the row itself, so the log can say which one it was."""
    if action not in ACTIONS:
        raise ValueError(f"Unlisted activity: {action}")
    if thing is not None and thing.id is None:
        thing.id = uuid.uuid4()  # a new row gets one when it is saved, which is too late for this
    db.add(AuditEvent(
        target_id=thing.id if thing is not None else None,
        workspace_id=workspace_id, user_id=user.id, actor=user.email, action=action,
        target=(target or "")[:500] or None, detail=detail, via=via, created_at=datetime.now(UTC),
    ))


async def page(db: AsyncSession, workspace_id: uuid.UUID, *, limit: int, **filters: Any) -> tuple[list[AuditEvent], bool]:
    """One page, and whether there is more. The next one starts before the time of the last event here."""
    rows = await list_events(db, workspace_id, limit=limit + 1, **filters)
    if len(rows) <= limit:
        return rows, False
    # Events saved together can share a time. All of them go on this page, or the next would skip them.
    edge = rows[limit - 1].created_at
    tied = await list_events(db, workspace_id, limit=_TIED, **{**filters, "before": None, "at": edge})
    rows = [e for e in rows if e.created_at > edge] + tied
    older = await list_events(db, workspace_id, limit=1, **{**filters, "before": edge})
    return rows, bool(older)


async def list_events(
    db: AsyncSession, workspace_id: uuid.UUID, *, limit: int = 50,
    before: datetime | None = None, at: datetime | None = None, area: str | None = None, actor: str | None = None,
) -> list[AuditEvent]:
    stmt = select(AuditEvent).where(AuditEvent.workspace_id == workspace_id)
    if before:
        stmt = stmt.where(AuditEvent.created_at < before)
    if at:
        stmt = stmt.where(AuditEvent.created_at == at)
    if area:
        stmt = stmt.where(AuditEvent.action.startswith(f"{area}.", autoescape=True))
    if actor:
        stmt = stmt.where(AuditEvent.actor == actor)
    rows = await db.execute(stmt.order_by(AuditEvent.created_at.desc(), AuditEvent.id.desc()).limit(limit))
    return list(rows.scalars())


def _cell(value: Any) -> str:
    """Spreadsheets run text that starts like a formula, so take that away."""
    text = "" if value is None else str(value)
    return f"'{text}" if text[:1] in ("=", "+", "-", "@", "\t", "\r") else text


def to_csv(events: list[AuditEvent]) -> str:
    out = io.StringIO()
    writer = csv.writer(out)
    writer.writerow(["time_utc", "person", "action", "target", "via", "detail"])
    for e in events:
        detail = "; ".join(f"{k}: {v}" for k, v in (e.detail or {}).items() if v not in (None, ""))
        writer.writerow([_cell(v) for v in (
            e.created_at.isoformat(), e.actor, ACTIONS.get(e.action, e.action), e.target, e.via, detail,
        )])
    return out.getvalue()
