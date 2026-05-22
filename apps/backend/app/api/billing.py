"""Billing endpoints — Stripe checkout, portal, webhook, usage.

All endpoints except /billing/webhook return 503 when BILLING_ENABLED=false.
The webhook endpoint always returns 200 (no-op) to safely absorb Stripe replays
even in bootstrap deployments.
"""
from __future__ import annotations

import logging

from fastapi import APIRouter, Depends, HTTPException, Request, Response
from pydantic import BaseModel
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database.session import get_db
from app.dependencies import get_current_user
from app.models.user import User
from app.services import billing_service

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["billing"])

_BILLING_DISABLED = HTTPException(503, detail="billing disabled in this deployment")


class CheckoutRequest(BaseModel):
    plan: str  # 'pro' | 'business'


@router.get("/plans")
async def get_plans() -> dict:
    """Return static plan limits — always available regardless of BILLING_ENABLED."""
    return billing_service.PLAN_LIMITS


@router.get("/usage")
async def get_usage(
    user: User = Depends(get_current_user),
):
    """Return this month's usage counters for the authenticated user.

    In bootstrap profile (BILLING_ENABLED=false) all counters return 0 since
    usage is not tracked per-user — only the workspace-level Redis daily ceiling applies.
    """
    plan = user.plan or "free"
    limits = billing_service.PLAN_LIMITS.get(plan, billing_service.PLAN_LIMITS["free"])

    return {
        "plan": plan,
        "billing_enabled": settings.BILLING_ENABLED,
        "ai_queries_used": 0,
        "ai_queries_limit": limits["ai_queries_per_month"],
        "sql_queries_used": 0,
        "sql_queries_limit": limits["sql_queries_per_month"],
        "pdf_exports_used": 0,
        "pdf_exports_limit": limits["pdf_exports_per_month"],
    }


@router.post("/checkout")
async def create_checkout(
    body: CheckoutRequest,
    user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    if not settings.BILLING_ENABLED:
        raise _BILLING_DISABLED

    if body.plan not in ("pro", "business"):
        raise HTTPException(400, "plan must be 'pro' or 'business'")

    try:
        checkout_url, customer_id = await billing_service.create_checkout_session(user, body.plan)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        logger.error("Stripe checkout error: %s", exc)
        raise HTTPException(503, "Billing service temporarily unavailable") from exc

    # Persist the Stripe customer ID if it was newly created.
    if customer_id and str(getattr(user, "stripe_id", None) or "") != customer_id:
        user.stripe_id = customer_id  # type: ignore[assignment]
        await db.commit()

    return {"checkout_url": checkout_url}


@router.get("/portal")
async def billing_portal(
    user: User = Depends(get_current_user),
):
    if not settings.BILLING_ENABLED:
        raise _BILLING_DISABLED

    try:
        portal_url = await billing_service.create_portal_session(user)
    except ValueError as exc:
        raise HTTPException(400, str(exc)) from exc
    except RuntimeError as exc:
        logger.error("Stripe portal error: %s", exc)
        raise HTTPException(503, "Billing service temporarily unavailable") from exc

    return {"portal_url": portal_url}


@router.post("/webhook")
async def stripe_webhook(request: Request) -> Response:
    """
    Stripe sends events here. Always returns 200 — even in bootstrap mode — so
    Stripe stops retrying after a deployment-profile switch.
    """
    payload = await request.body()
    sig_header = request.headers.get("Stripe-Signature", "")

    if not settings.BILLING_ENABLED:
        # No-op: acknowledge receipt without processing.
        return Response(status_code=200)

    if not sig_header:
        raise HTTPException(400, "Missing Stripe-Signature header")

    try:
        billing_service.handle_webhook_event(payload, sig_header)
    except ValueError as exc:
        logger.warning("Stripe webhook rejected: %s", exc)
        raise HTTPException(400, str(exc)) from exc
    except Exception as exc:
        logger.error("Stripe webhook handler error: %s", exc, exc_info=True)
        raise HTTPException(500, "Webhook processing failed") from exc

    return Response(status_code=200)
