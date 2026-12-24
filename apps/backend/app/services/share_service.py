"""Public, read-only links: one to an investigation, and closing any link that shows a private column."""
from __future__ import annotations

import secrets
import uuid
from collections.abc import Collection
from datetime import UTC, datetime, timedelta
from typing import Any

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dashboard import Dashboard
from app.models.dataset import Dataset
from app.models.investigation import Investigation
from app.models.sharing import ShareLink
from app.services import dashboard_service, privacy


class CannotShare(ValueError):
    """The message is safe to show."""


def _open() -> Any:
    now = datetime.now(UTC)
    return ShareLink.revoked_at.is_(None) & (ShareLink.expires_at.is_(None) | (ShareLink.expires_at > now))


async def current(db: AsyncSession, investigation_id: uuid.UUID) -> ShareLink | None:
    return await db.scalar(
        select(ShareLink).where(ShareLink.investigation_id == investigation_id, _open())
        .order_by(ShareLink.created_at.desc()).limit(1)
    )


async def revoke(db: AsyncSession, investigation_id: uuid.UUID) -> int:
    """Close every open link to it. A closed link never opens again: sharing again makes a new one."""
    rows = await db.execute(select(ShareLink).where(ShareLink.investigation_id == investigation_id, _open()))
    links = list(rows.scalars())
    for link in links:
        link.revoked_at = datetime.now(UTC)
    return len(links)


def shows(result: dict[str, Any] | None, columns: Collection[str]) -> bool:
    """Whether an investigation uses any of these columns. It may be older than the decision to hide them."""
    return any(privacy.shows_private(e.get("sql"), e, list(columns)) for e in (result or {}).get("evidence", []))


async def close_links_showing(db: AsyncSession, dataset: Dataset, columns: set[str]) -> int:
    """End every public link that shows one of these columns. Returns how many. The caller commits."""
    if not columns:
        return 0
    closed = 0
    links = await db.execute(
        select(ShareLink, Investigation.result)
        .join(Investigation, Investigation.id == ShareLink.investigation_id)
        .where(Investigation.dataset_id == dataset.id, _open())
    )
    for link, result in links.all():
        if shows(result, columns):
            link.revoked_at = datetime.now(UTC)
            closed += 1
    boards = await db.scalars(
        select(Dashboard).where(Dashboard.workspace_id == dataset.workspace_id, dashboard_service.is_open())
    )
    for board in boards.all():
        layout = dashboard_service.known_widgets(board.layout_json)
        if await dashboard_service.private_widgets(db, layout, dataset.workspace_id, of=(dataset.id, columns)):
            dashboard_service.close_link(board)
            closed += 1
    return closed


async def share(
    db: AsyncSession, row: Investigation, user_id: uuid.UUID, *, days: int | None, include_receipts: bool
) -> ShareLink:
    if row.status != "done" or not row.result:
        raise CannotShare("This investigation has not finished, so there is nothing to share yet.")
    dataset = await db.get(Dataset, row.dataset_id)
    if dataset and shows(row.result, privacy.marked_columns(dataset)):
        raise CannotShare("This uses a column that has since been marked private. Run it again, then share the new one.")
    await revoke(db, row.id)
    link = ShareLink(
        investigation_id=row.id, created_by=user_id, slug=secrets.token_urlsafe(18),
        include_receipts=include_receipts, views=0,
        expires_at=datetime.now(UTC) + timedelta(days=days) if days else None,
    )
    db.add(link)
    return link


def data_loaded_at(
    result: dict[str, Any] | None, steps: list[dict[str, Any]] | None, last_refreshed: datetime | None
) -> datetime | None:
    """When the data behind an investigation was loaded. None when it was replaced half way.

    Older investigations did not keep it. For those it is only known until the next load.
    """
    if result and "data_loaded_at" in result:
        return datetime.fromisoformat(result["data_loaded_at"]) if result["data_loaded_at"] else None
    if not steps or not last_refreshed:
        return None
    loaded = last_refreshed.replace(tzinfo=last_refreshed.tzinfo or UTC)
    return loaded if loaded <= datetime.fromisoformat(steps[0]["at"]) else None


async def read(db: AsyncSession, slug: str) -> dict[str, Any] | None:
    """What a visitor sees. The dataset's id, its workspace and its people are left out."""
    found = (await db.execute(
        select(
            ShareLink, Investigation.title, Investigation.params, Investigation.result, Investigation.completed_at,
            Investigation.steps, Dataset.name, Dataset.last_refreshed, Dataset.sensitive_columns, Dataset.schema_info,
        )
        .join(Investigation, Investigation.id == ShareLink.investigation_id)
        .join(Dataset, Dataset.id == Investigation.dataset_id)
        .where(ShareLink.slug == slug, _open())
    )).first()
    # A reload can mark a column private without anyone pressing a button.
    if not found or shows(found.result, privacy.marked_columns(found)):
        return None
    link = found.ShareLink
    # Added in the database, so two visitors at once are both counted.
    await db.execute(update(ShareLink).where(ShareLink.id == link.id).values(views=ShareLink.views + 1))
    await db.commit()
    loaded = data_loaded_at(found.result, found.steps, found.last_refreshed)
    result = dict(found.result or {})
    # Why a model's draft was turned down is for us, and it quotes the draft.
    result["story"] = {k: v for k, v in (result.get("story") or {}).items() if k != "rejected_draft"}
    if not link.include_receipts:
        result["evidence"] = [
            {k: v for k, v in e.items() if k != "sql"} for e in result.get("evidence", [])
        ]
    return {
        "title": found.title, "dataset_name": found.name, "question": (found.params or {}).get("question"),
        "completed_at": found.completed_at.isoformat() if found.completed_at else None,
        "data_loaded_at": loaded.isoformat() if loaded else None,
        "include_receipts": link.include_receipts, "result": result,
    }
