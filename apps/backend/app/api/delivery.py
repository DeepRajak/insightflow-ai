"""Where the Brief is sent."""

import uuid
from typing import Any, Literal

from fastapi import APIRouter, Depends, HTTPException, Request
from pydantic import BaseModel, Field
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database.session import get_db
from app.dependencies import Access, look_again, require_admin
from app.middleware.rate_limit import limiter
from app.models.sharing import DeliveryChannel
from app.services import audit, delivery_service
from app.services.delivery_service import DeliveryFailed

router = APIRouter(prefix="/delivery", tags=["delivery"])
MAX_CHANNELS = 20


class ChannelCreate(BaseModel):
    kind: Literal["email", "slack", "webhook"]
    cadence: Literal["daily", "weekly"] = "daily"
    only_news: bool = True
    url: str | None = Field(default=None, max_length=2000)
    user_ids: list[uuid.UUID] = Field(default=[], max_length=50)


class ChannelUpdate(BaseModel):
    cadence: Literal["daily", "weekly"] | None = None
    only_news: bool | None = None
    active: bool | None = None


def _as_dict(c: DeliveryChannel) -> dict[str, Any]:
    return {
        "id": str(c.id), "kind": c.kind, "label": c.label, "cadence": c.cadence, "only_news": c.only_news,
        "active": c.active, "last_error": c.last_error,
        "last_sent_at": c.last_sent_at.isoformat() if c.last_sent_at else None,
        "last_checked_at": c.last_checked_at.isoformat() if c.last_checked_at else None,
    }


async def _owned(db: AsyncSession, channel_id: uuid.UUID, access: Access) -> DeliveryChannel:
    row = await db.get(DeliveryChannel, channel_id)
    if not row or row.workspace_id != access.workspace.id:
        raise HTTPException(404, "Delivery not found")
    return row


@router.get("")
async def list_channels(
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict[str, Any]:
    rows = await db.execute(
        select(DeliveryChannel).where(DeliveryChannel.workspace_id == access.workspace.id)
        .order_by(DeliveryChannel.created_at)
    )
    return {"channels": [_as_dict(c) for c in rows.scalars()], "email_ready": delivery_service.email_ready()}


@router.get("/preview")
async def preview(
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    """Exactly what would be sent now."""
    message = await delivery_service.compose(db, access.workspace)
    return {"subject": delivery_service.subject(message), "text": delivery_service.as_text(message)}


@router.post("", status_code=201)
@limiter.limit("10/minute")
async def add_channel(
    request: Request, payload: ChannelCreate,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    have = await db.scalar(
        select(func.count(DeliveryChannel.id)).where(DeliveryChannel.workspace_id == access.workspace.id)
    )
    if (have or 0) >= MAX_CHANNELS:
        raise HTTPException(409, f"This workspace has {MAX_CHANNELS} deliveries, which is the most it can have. Remove one first.")
    try:
        row, secret = await delivery_service.build_channel(
            db, access.workspace, access.user, kind=payload.kind, cadence=payload.cadence,
            only_news=payload.only_news, url=payload.url, user_ids=[str(u) for u in payload.user_ids],
        )
    except DeliveryFailed as exc:
        raise HTTPException(400, str(exc)) from exc
    await look_again(db, access)
    db.add(row)
    audit.record(db, access.workspace.id, access.user, "delivery.added", row.label, kind=row.kind, cadence=row.cadence)
    await db.commit()
    return {**_as_dict(row), "secret": secret}


@router.put("/{channel_id}")
async def change_channel(
    channel_id: uuid.UUID, payload: ChannelUpdate,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, Any]:
    row = await _owned(db, channel_id, access)
    sent = payload.model_dump(exclude_none=True)
    changes = {key: value for key, value in sent.items() if getattr(row, key) != value}
    if not changes:
        return _as_dict(row)
    for key, value in changes.items():
        setattr(row, key, value)
    if changes.get("active"):
        try:
            delivery_service.clear_failure(row)  # a fresh start, with all its tries again
        except DeliveryFailed as exc:
            raise HTTPException(409, str(exc)) from exc
    audit.record(db, access.workspace.id, access.user, "delivery.changed", row.label, **changes)
    await db.commit()
    return _as_dict(row)


@router.post("/{channel_id}/test")
@limiter.limit("5/minute")
async def test_channel(
    request: Request, channel_id: uuid.UUID,
    access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db),
) -> dict[str, str]:
    row = await _owned(db, channel_id, access)
    audit.record(db, access.workspace.id, access.user, "delivery.tested", row.label)
    await db.commit()
    try:
        await delivery_service.send(db, row, await delivery_service.compose(db, access.workspace), test=True)
    except DeliveryFailed as exc:
        # Not 502, although it is one: the proxy in front of the server replaces those with a page of its own.
        raise HTTPException(400, str(exc)) from exc
    delivery_service.clear_failure(row)
    await db.commit()
    return {"status": "sent"}


@router.delete("/{channel_id}")
async def remove_channel(
    channel_id: uuid.UUID, access: Access = Depends(require_admin), db: AsyncSession = Depends(get_db)
) -> dict[str, str]:
    row = await _owned(db, channel_id, access)
    audit.record(db, access.workspace.id, access.user, "delivery.removed", row.label)
    await db.delete(row)
    await db.commit()
    return {"status": "removed"}
