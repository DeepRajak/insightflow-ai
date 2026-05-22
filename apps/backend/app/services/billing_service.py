"""Stripe billing service — Profile A only. All calls are gated on BILLING_ENABLED."""
from __future__ import annotations

import logging
from typing import TYPE_CHECKING

if TYPE_CHECKING:
    from app.models.user import User

logger = logging.getLogger(__name__)

PLAN_LIMITS = {
    "free": {
        "max_sources": 3,
        "max_file_size_mb": 10,
        "ai_queries_per_month": 50,
        "sql_queries_per_month": 100,
        "max_dashboards": 3,
        "pdf_exports_per_month": 0,
        "max_metrics_per_dataset": 10,
        "db_connectors": False,
        "warehouse_connectors": False,
        "api_connector": False,
        "cloud_storage": False,
        "mcp_api_keys_max": 0,
        "insights_channels": ["in_app"],
        "ai_overage_per_query_cents": None,
    },
    "pro": {
        "max_sources": 10,
        "max_file_size_mb": 500,
        "ai_queries_per_month": 1000,
        "sql_queries_per_month": -1,
        "max_dashboards": 20,
        "pdf_exports_per_month": 5,
        "max_metrics_per_dataset": -1,
        "db_connectors": True,
        "warehouse_connectors": False,
        "api_connector": True,
        "cloud_storage": False,
        "mcp_api_keys_max": 1,
        "insights_channels": ["in_app", "email"],
        "ai_overage_per_query_cents": 2,
    },
    "business": {
        "max_sources": -1,
        "max_file_size_mb": 2048,
        "ai_queries_per_month": 10000,
        "sql_queries_per_month": -1,
        "max_dashboards": -1,
        "pdf_exports_per_month": -1,
        "max_metrics_per_dataset": -1,
        "db_connectors": True,
        "warehouse_connectors": True,
        "api_connector": True,
        "cloud_storage": True,
        "mcp_api_keys_max": 10,
        "insights_channels": ["in_app", "email", "slack", "webhook"],
        "ai_overage_per_query_cents": 1.5,
    },
}


def _stripe():
    """Lazy-import Stripe so the module loads cleanly when billing is disabled."""
    try:
        import stripe as _stripe_lib
    except ImportError as exc:
        raise RuntimeError("stripe package not installed — run: pip install stripe") from exc
    from app.config import settings
    if not settings.STRIPE_SECRET_KEY:
        raise RuntimeError("STRIPE_SECRET_KEY is not set")
    _stripe_lib.api_key = settings.STRIPE_SECRET_KEY
    return _stripe_lib


async def create_checkout_session(user: "User", plan: str) -> str:
    """Returns a Stripe Checkout URL for the given plan upgrade."""
    from app.config import settings

    stripe = _stripe()

    price_id = {
        "pro": settings.STRIPE_PRICE_PRO,
        "business": settings.STRIPE_PRICE_BUSINESS,
    }.get(plan)

    if not price_id:
        raise ValueError(f"Unknown plan: {plan}")

    # Ensure the user has a Stripe customer record.
    customer_id: str | None = getattr(user, "stripe_id", None) or None
    if not customer_id:
        customer = stripe.Customer.create(email=user.email, name=user.name)
        customer_id = customer.id
        # The caller must persist this back to the DB — returned so the route handler can.

    session = stripe.checkout.Session.create(
        customer=customer_id,
        mode="subscription",
        line_items=[{"price": price_id, "quantity": 1}],
        success_url=f"{settings.FRONTEND_URL}/settings/billing?success=true",
        cancel_url=f"{settings.FRONTEND_URL}/settings/billing",
        metadata={"user_id": str(user.id), "plan": plan},
    )
    return session.url, customer_id  # type: ignore[return-value]


async def create_portal_session(user: "User") -> str:
    """Returns a Stripe Billing Portal URL."""
    from app.config import settings

    stripe = _stripe()
    if not user.stripe_id:  # type: ignore[union-attr]
        raise ValueError("User has no Stripe customer ID — they must checkout first")

    session = stripe.billing_portal.Session.create(
        customer=user.stripe_id,
        return_url=f"{settings.FRONTEND_URL}/settings/billing",
    )
    return session.url


def handle_webhook_event(payload: bytes, sig_header: str) -> None:
    """Verify signature and process Stripe webhook events."""
    from app.config import settings

    stripe = _stripe()
    if not settings.STRIPE_WEBHOOK_SECRET:
        raise RuntimeError("STRIPE_WEBHOOK_SECRET is not set")

    try:
        event = stripe.Webhook.construct_event(payload, sig_header, settings.STRIPE_WEBHOOK_SECRET)
    except stripe.error.SignatureVerificationError as exc:
        raise ValueError("Invalid Stripe signature") from exc

    _dispatch_event(event)


def _dispatch_event(event: dict) -> None:
    """Route Stripe event types to their handlers. Runs synchronously (called from a sync context)."""
    event_type: str = event.get("type", "")
    data = event.get("data", {}).get("object", {})

    if event_type in ("customer.subscription.created", "customer.subscription.updated"):
        _handle_subscription_change(data)
    elif event_type == "customer.subscription.deleted":
        _handle_subscription_deleted(data)
    elif event_type == "invoice.payment_failed":
        _handle_payment_failed(data)
    else:
        logger.debug("Unhandled Stripe event: %s", event_type)


def _handle_subscription_change(subscription: dict) -> None:
    """Map Stripe price ID → plan name and update user record."""
    from app.config import settings
    from app.database.session import SyncSession
    from app.models.user import User
    from sqlalchemy import select

    customer_id: str = subscription.get("customer", "")
    items = subscription.get("items", {}).get("data", [])
    price_id: str = items[0].get("price", {}).get("id", "") if items else ""

    plan = "free"
    if price_id == settings.STRIPE_PRICE_PRO:
        plan = "pro"
    elif price_id == settings.STRIPE_PRICE_BUSINESS:
        plan = "business"

    with SyncSession() as db:
        user = db.execute(select(User).where(User.stripe_id == customer_id)).scalar_one_or_none()
        if user:
            user.plan = plan
            db.commit()
            logger.info("Updated plan to %s for customer %s", plan, customer_id)
        else:
            logger.warning("Received subscription event for unknown customer %s", customer_id)


def _handle_subscription_deleted(subscription: dict) -> None:
    """Downgrade user to free when subscription is cancelled."""
    from app.database.session import SyncSession
    from app.models.user import User
    from sqlalchemy import select

    customer_id: str = subscription.get("customer", "")
    with SyncSession() as db:
        user = db.execute(select(User).where(User.stripe_id == customer_id)).scalar_one_or_none()
        if user:
            user.plan = "free"
            db.commit()
            logger.info("Subscription cancelled, reverted %s to free", customer_id)


def _handle_payment_failed(invoice: dict) -> None:
    """Send dunning email via Resend when payment fails."""
    customer_id: str = invoice.get("customer", "")
    customer_email: str = invoice.get("customer_email", "")

    if not customer_email:
        logger.warning("Payment failed for customer %s but no email in payload", customer_id)
        return

    try:
        import resend  # type: ignore[import-untyped]
        from app.config import settings

        if not settings.RESEND_API_KEY:
            logger.warning("RESEND_API_KEY not set — skipping dunning email")
            return

        resend.api_key = settings.RESEND_API_KEY
        resend.Emails.send({
            "from": "InsightFlow <billing@insightflow.ai>",
            "to": customer_email,
            "subject": "Payment failed — action required",
            "html": (
                "<p>Hi,</p>"
                "<p>We were unable to process your InsightFlow payment. "
                "Please update your payment method to keep your subscription active.</p>"
                f"<p><a href='{settings.FRONTEND_URL}/settings/billing'>Update payment method</a></p>"
            ),
        })
        logger.info("Dunning email sent to %s", customer_email)
    except Exception as exc:
        logger.error("Failed to send dunning email: %s", exc)
