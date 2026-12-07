"""Subscriptions, usage, invoices and Stripe. Owners change or cancel the plan; owners and managers read it.

The Stripe webhook is the only route without a login. It is protected by the signature check instead,
and nothing is read or written before that check passes.
"""

import logging
import time
from contextlib import contextmanager
from typing import Iterator, cast
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import Tenant, User
from app.security.permissions import BILLING_ADMIN_ROLES, BILLING_READ_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.billing import service, sync
from app.services.billing.plans import PLANS
from app.services.billing.stripe_gateway import (
    BillingNotConfigured,
    StripeError,
    StripeUnavailable,
    is_usable_secret_key,
)
from app.services.billing.usage import latest_subscription, measure
from app.services.billing.webhooks import (
    MalformedEventError,
    WebhookSignatureError,
    parse_event,
    record_and_apply,
    verify_signature,
)
from app.services.clock import utc_now

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/billing", tags=["Billing"])


class CheckoutRequest(BaseModel):
    plan: str = Field(min_length=1, max_length=30)


@contextmanager
def _billing_errors() -> Iterator[None]:
    """Turn billing and Stripe failures into HTTP errors. Stripe's own text is logged, never returned."""
    try:
        yield
    except service.BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.message) from exc
    except BillingNotConfigured as exc:
        logger.warning("Billing was used before the platform Stripe account is configured")
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Billing is not configured on this platform."
        ) from exc
    except StripeError as exc:
        logger.warning("Stripe rejected a billing request: HTTP %s %s %s", exc.status_code, exc.code, exc.message)
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The payment provider rejected the request. Try again or contact support.",
        ) from exc
    except StripeUnavailable as exc:
        logger.warning("Stripe could not be reached for a billing request")
        raise HTTPException(
            status_code=status.HTTP_502_BAD_GATEWAY,
            detail="The payment provider could not be reached. Try again shortly.",
        ) from exc


async def _tenant(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


@router.get("/plans")
async def list_plans(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Every plan with its price, limits and features. Any signed-in member can see them."""
    tenant = await _tenant(db, tenant_id)
    configured = is_usable_secret_key(settings.STRIPE_SECRET_KEY)
    return service.catalogue(cast("str", tenant.plan), configured)


@router.get("/subscription")
async def get_subscription(
    current_user: User = Depends(require_role(*BILLING_READ_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get current subscription"""
    subscription = await latest_subscription(db, tenant_id)

    if not subscription:
        # No subscription record: the workspace is on the plan stored on its tenant (starter by default).
        tenant = await db.get(Tenant, tenant_id)
        return {
            "plan": tenant.plan if tenant else "starter",
            "status": "active",
            "billing_cycle_start": None,
            "billing_cycle_end": None,
        }

    return {
        "plan": subscription.plan,
        "status": subscription.status,
        "billing_cycle_start": subscription.billing_cycle_start,
        "billing_cycle_end": subscription.billing_cycle_end,
        "amount_monthly": subscription.amount_monthly,
        "stripe_subscription_id": subscription.stripe_subscription_id,
        "cancel_at_period_end": subscription.cancel_at_period_end,
    }


@router.post("/checkout")
async def start_checkout(
    data: CheckoutRequest,
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Open a Stripe Checkout page for a paid plan. The browser is sent to the returned URL."""
    tenant = await _tenant(db, tenant_id)
    with _billing_errors():
        url = await service.start_checkout(db, tenant, data.plan)
    return {"checkout_url": url}


@router.post("/upgrade")
async def upgrade_plan(
    new_plan: str,
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the plan of an active subscription. Paid changes are prorated by Stripe."""
    tenant = await _tenant(db, tenant_id)
    with _billing_errors():
        return await service.change_plan(db, tenant, new_plan)


@router.get("/usage")
async def get_usage(
    current_user: User = Depends(require_role(*BILLING_READ_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Measured usage for the current billing period, against the limits of the workspace's plan."""
    tenant = await _tenant(db, tenant_id)
    plan = PLANS.get(cast("str", tenant.plan), PLANS["starter"])
    snapshot = await measure(db, tenant_id, utc_now())

    return {
        "plan": plan.key,
        "period_start": snapshot.period.start.isoformat(),
        "period_end": snapshot.period.end.isoformat(),
        "calls_this_month": snapshot.calls,
        "calls_limit": plan.calls_per_month,
        "minutes_this_month": snapshot.minutes,
        "minutes_limit": plan.minutes_per_month,
        "seats_used": snapshot.seats_used,
        "seats_limit": plan.seats,
        "sms_sent": snapshot.sms_sent,
        "sms_limit": plan.sms_per_month,
        "storage_gb": snapshot.storage_gb,
        "storage_limit": plan.storage_gb,
    }


@router.post("/cancel")
async def cancel_subscription(
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Cancel subscription. A Stripe subscription ends at the close of the paid period."""
    tenant = await _tenant(db, tenant_id)
    with _billing_errors():
        return await service.cancel_subscription(db, tenant, utc_now())


@router.post("/portal")
async def open_portal(
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """A Stripe-hosted page where the workspace updates its payment method and reads its invoices."""
    tenant = await _tenant(db, tenant_id)
    with _billing_errors():
        url = await service.open_billing_portal(db, tenant)
    return {"portal_url": url}


@router.get("/invoices")
async def list_invoices(
    current_user: User = Depends(require_role(*BILLING_READ_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's invoices, newest first. Each links to Stripe's hosted invoice page."""
    invoices = await service.list_invoices(db, tenant_id)
    return [service.invoice_view(invoice) for invoice in invoices]


@router.post("/webhooks/stripe")
async def stripe_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Stripe events. The signature is checked before anything is read or written.

    Answers 200 once the event is applied or was already applied. Answers 400 for a bad signature or body,
    503 when the signing secret is not set, and 503 when the event names a workspace not linked yet, so
    Stripe retries it after the checkout that links the workspace has been applied.
    """
    secret = settings.STRIPE_WEBHOOK_SECRET.strip()
    if not secret:
        raise HTTPException(status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="Stripe webhooks are not configured.")

    payload = await request.body()
    try:
        verify_signature(payload, request.headers.get("Stripe-Signature"), secret, now=time.time())
    except WebhookSignatureError as exc:
        logger.warning("Rejected a Stripe webhook: %s", exc)
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Invalid signature") from exc

    try:
        event = parse_event(payload)
    except MalformedEventError as exc:
        raise HTTPException(status_code=status.HTTP_400_BAD_REQUEST, detail="Malformed event") from exc

    try:
        outcome = await record_and_apply(db, event)
        await db.commit()
    except sync.TenantNotLinked as exc:
        await db.rollback()
        logger.info("Stripe event %s names a workspace not linked yet; Stripe will retry", event["id"])
        raise HTTPException(
            status_code=status.HTTP_503_SERVICE_UNAVAILABLE, detail="The workspace is not linked yet. Retry later."
        ) from exc
    return {"received": True, "outcome": outcome, "event_id": event["id"]}
