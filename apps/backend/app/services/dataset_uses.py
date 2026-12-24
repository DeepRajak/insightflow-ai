"""What was built on a dataset: investigations, goals and dashboards. Read before changing or deleting it."""
from __future__ import annotations

from typing import Any

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.dataset import Dataset
from app.models.investigation import Investigation
from app.models.monitoring import Goal
from app.services import dashboard_service
from app.services.profile import format_value, humanise

NEWEST = 5  # investigations; the rest are on their own page


async def uses(db: AsyncSession, dataset: Dataset) -> dict[str, list[dict[str, str]]]:
    investigations = await db.execute(
        select(Investigation.id, Investigation.title)
        .where(Investigation.dataset_id == dataset.id, Investigation.status == "done")
        .order_by(Investigation.created_at.desc()).limit(NEWEST)
    )
    # Its progress holds every day of the period, so only the words are read.
    goals = await db.execute(
        select(
            Goal.id, Goal.metric, Goal.grain, Goal.target, Goal.direction,
            *(Goal.progress[key].as_string().label(key) for key in ("metric_label", "format", "currency")),
        ).where(Goal.dataset_id == dataset.id).order_by(Goal.created_at)
    )
    return {
        "investigations": [{"id": str(i.id), "title": i.title} for i in investigations],
        "goals": [{"id": str(g.id), "label": goal_label(g)} for g in goals],
        "dashboards": [
            {"id": str(d.id), "name": d.name}
            for d in await dashboard_service.boards_using(db, dataset.id, dataset.workspace_id)
        ],
    }


def goal_label(goal: Any) -> str:
    """ "Revenue, at least £80,000 per month". A goal that cannot be worked out has no label or format of its own."""
    target = format_value(goal.target, goal.format or "number", goal.currency or "")
    bound = "at most" if goal.direction == "at_most" else "at least"
    return f"{goal.metric_label or humanise(goal.metric)}, {bound} {target} per {goal.grain}"
