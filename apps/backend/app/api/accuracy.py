"""The live test on the accuracy page: hide a change in a made-up shop, see if it is found.

Open to anyone. No account, no database and no AI model are involved. It takes a few names
from a fixed list, so there is nothing to inject.
"""

import asyncio
import secrets
from datetime import UTC, datetime
from typing import Any, Literal

from fastapi import APIRouter, HTTPException, Request
from pydantic import BaseModel, Field

from app.middleware.rate_limit import limiter
from app.services import planted
from app.services.sample_data import Change

router = APIRouter(prefix="/accuracy", tags=["accuracy"])

# One at a time: each holds a small database in memory, and the free server has 512 MB.
_ONE = asyncio.Semaphore(1)
_WAIT_SECONDS = 20


class Hidden(BaseModel):
    region: Literal["West", "North", "South", "East"] | None = None
    product: Literal["Trail Pack", "Rain Shell", "Camp Mug", "Wool Socks"] | None = None
    change_pct: int = Field(ge=-90, le=200)


@router.post("/try")
@limiter.limit("12/minute")
async def try_it(request: Request, hidden: Hidden) -> dict[str, Any]:
    change = Change(hidden.region, hidden.product, 1 + hidden.change_pct / 100) if hidden.change_pct else None
    try:
        await asyncio.wait_for(_ONE.acquire(), timeout=_WAIT_SECONDS)
    except TimeoutError as exc:
        raise HTTPException(503, "Several people are trying this at once. Try again in a moment.") from exc
    try:
        result = await planted.investigate(datetime.now(UTC).date(), change, seed=secrets.randbelow(10**9))
    finally:
        _ONE.release()
    return {
        "outcome": planted.outcome(result, change), "hidden": hidden.model_dump(),
        "share_of_sales": planted.weight(change) if change else 0, "result": result,
    }
