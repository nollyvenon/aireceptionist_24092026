"""The billing actions a workspace owner takes: start a paid plan, change it, cancel it, open the portal.

Stripe is called only when a change needs it. Cancelling a subscription that was never sent to Stripe,
for example one recorded locally, completes without the platform account being configured.
Every Stripe write carries a fresh idempotency key, so a retried request cannot charge or change twice.
"""

from __future__ import annotations

from datetime import datetime
from typing import Any, cast
from uuid import UUID, uuid4

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import Invoice, Subscription, Tenant
from app.services.billing import sync
from app.services.billing.columns import assign
from app.services.billing.plans import (
    DEFAULT_PLAN,
    PLAN_ORDER,
    PLANS,
    STARTER,
    Plan,
    UnknownPlanError,
    get_plan,
    stripe_price_id,
)
from app.services.billing.stripe_gateway import StripeGateway, platform_gateway

# Replaced in tests with a gateway that talks to a fake Stripe. Production uses the platform account.
GATEWAY_FACTORY = platform_gateway


class BillingError(Exception):
    """A billing action refused for a reason the workspace can act on. The message is for the workspace."""

    def __init__(self, status_code: int, message: str) -> None:
        super().__init__(message)
        self.status_code = status_code
        self.message = message


def _checkout_urls() -> tuple[str, str]:
    base = settings.FRONTEND_URL.rstrip("/")
    return (
        f"{base}/dashboard/billing?checkout=success",
        f"{base}/dashboard/billing?checkout=cancelled",
    )


def _portal_return_url() -> str:
    return f"{settings.FRONTEND_URL.rstrip('/')}/dashboard/billing"


def _iso(value: object) -> str | None:
    """An ISO timestamp for a stored value, or None when it is not set."""
    return value.isoformat() if isinstance(value, datetime) else None


def _plan_or_400(plan_key: str) -> Plan:
    try:
        return get_plan(plan_key)
    except UnknownPlanError as exc:
        raise BillingError(400, "Invalid plan") from exc


def _price_for(plan: Plan) -> str:
    price = stripe_price_id(plan)
    if not price:
        raise BillingError(503, f"The {plan.name} plan is not available to buy yet.")
    return price


def catalogue(current_plan_key: str, billing_configured: bool) -> dict[str, Any]:
    """Every plan with its limits and features, for the pricing views."""
    plans = []
    for key in PLAN_ORDER:
        plan = PLANS[key]
        plans.append(
            {
                "key": plan.key,
                "name": plan.name,
                "monthly_price_cents": plan.monthly_price_cents,
                "currency": plan.currency,
                "calls_per_month": plan.calls_per_month,
                "minutes_per_month": plan.minutes_per_month,
                "seats": plan.seats,
                "sms_per_month": plan.sms_per_month,
                "storage_gb": plan.storage_gb,
                "features": sorted(plan.features),
                "self_serve": plan.self_serve,
                "available": plan.self_serve
                and bool(stripe_price_id(plan))
                and billing_configured,
            }
        )
    return {
        "current_plan": current_plan_key,
        "billing_configured": billing_configured,
        "plans": plans,
    }


async def _active_stripe_subscription(
    db: AsyncSession, tenant_id: UUID
) -> Subscription | None:
    subscription = await sync.latest_stripe_subscription(db, tenant_id)
    if subscription is not None and subscription.status in sync.ACTIVE_STATUSES:
        return subscription
    return None


async def start_checkout(db: AsyncSession, tenant: Tenant, plan_key: str) -> str:
    """Open a Stripe Checkout page for a new paid subscription. Returns the URL the browser opens."""
    plan = _plan_or_400(plan_key)
    if not plan.self_serve:
        raise BillingError(400, "The Starter plan is free and does not need checkout.")
    price = _price_for(plan)
    if await _active_stripe_subscription(db, cast("UUID", tenant.id)) is not None:
        raise BillingError(
            409,
            "This workspace already has an active subscription. Change the plan instead.",
        )

    gateway: StripeGateway = GATEWAY_FACTORY()
    customer = cast("str | None", tenant.stripe_customer_id)
    if not customer:
        customer = await gateway.create_customer(
            email=cast("str | None", tenant.billing_email) or cast("str", tenant.email),
            name=cast("str", tenant.name),
            tenant_id=str(tenant.id),
            idempotency_key=f"customer-{tenant.id}",
        )
        assign(tenant, stripe_customer_id=customer)
    success_url, cancel_url = _checkout_urls()
    url = await gateway.create_checkout_session(
        customer_id=customer,
        price_id=price,
        tenant_id=str(tenant.id),
        plan_key=plan.key,
        success_url=success_url,
        cancel_url=cancel_url,
        idempotency_key=f"checkout-{tenant.id}-{uuid4().hex}",
    )
    await db.commit()
    return url


async def change_plan(
    db: AsyncSession, tenant: Tenant, plan_key: str
) -> dict[str, Any]:
    """Change the workspace's plan. Paid changes update the Stripe subscription with proration."""
    target = _plan_or_400(plan_key)
    current_key = cast("str | None", tenant.plan) or DEFAULT_PLAN
    subscription = await _active_stripe_subscription(db, cast("UUID", tenant.id))

    if target.key == STARTER:
        if subscription is None:
            if current_key == STARTER:
                return {"status": "unchanged", "new_plan": STARTER}
            assign(tenant, plan=STARTER)
            await db.commit()
            return {"status": "downgraded", "new_plan": STARTER}
        if subscription.cancel_at_period_end:
            return {
                "status": "downgrade_scheduled",
                "new_plan": STARTER,
                "effective_at": _iso(subscription.billing_cycle_end),
            }
        gateway = GATEWAY_FACTORY()
        updated = await gateway.cancel_at_period_end(
            str(subscription.stripe_subscription_id),
            idempotency_key=f"cancel-{uuid4().hex}",
        )
        await sync.apply_subscription(db, tenant, updated, None)
        await db.commit()
        return {
            "status": "downgrade_scheduled",
            "new_plan": STARTER,
            "effective_at": _iso(subscription.billing_cycle_end),
        }

    if subscription is None:
        raise BillingError(
            409, "No active subscription. Start checkout to choose a paid plan."
        )
    if current_key == target.key and not subscription.cancel_at_period_end:
        return {"status": "unchanged", "new_plan": target.key}
    price = _price_for(target)

    gateway = GATEWAY_FACTORY()
    remote = await gateway.retrieve_subscription(
        str(subscription.stripe_subscription_id)
    )
    items = sync.as_mapping(remote.get("items")).get("data") or []
    if not items:
        raise BillingError(
            409, "The subscription has no price to change. Contact support."
        )
    updated = await gateway.update_subscription_price(
        str(subscription.stripe_subscription_id),
        item_id=str(items[0]["id"]),
        price_id=price,
        idempotency_key=f"plan-{tenant.id}-{uuid4().hex}",
    )
    await sync.apply_subscription(db, tenant, updated, None)
    await db.commit()
    if target.key == current_key:
        # Same plan, with a cancellation scheduled: choosing the plan again keeps the subscription.
        return {"status": "resumed", "new_plan": target.key}
    moved_up = (
        PLAN_ORDER.index(target.key) > PLAN_ORDER.index(current_key)
        if current_key in PLAN_ORDER
        else True
    )
    return {"status": "upgraded" if moved_up else "downgraded", "new_plan": target.key}


async def cancel_subscription(
    db: AsyncSession, tenant: Tenant, now: datetime
) -> dict[str, Any]:
    """Cancel the workspace's subscription. A Stripe subscription ends at the close of its paid period."""
    row = (
        await db.execute(
            select(Subscription)
            .where(Subscription.tenant_id == tenant.id)
            .order_by(desc(Subscription.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if row is None:
        raise BillingError(404, "Subscription not found")

    stripe_id = cast("str | None", row.stripe_subscription_id)
    status = cast("str", row.status)
    if stripe_id and status in sync.ACTIVE_STATUSES:
        if not row.cancel_at_period_end:
            gateway = GATEWAY_FACTORY()
            updated = await gateway.cancel_at_period_end(
                stripe_id, idempotency_key=f"cancel-{uuid4().hex}"
            )
            await sync.apply_subscription(db, tenant, updated, None)
        await db.commit()
        return {
            "status": "cancel_scheduled",
            "effective_at": _iso(row.billing_cycle_end),
        }

    if status != "cancelled":
        assign(row, status="cancelled", cancelled_at=now)
    assign(tenant, plan=DEFAULT_PLAN)
    await db.commit()
    return {"status": "cancelled"}


async def open_billing_portal(db: AsyncSession, tenant: Tenant) -> str:
    """A Stripe-hosted portal for the payment method and invoices. Needs a Stripe customer."""
    customer = cast("str | None", tenant.stripe_customer_id)
    if not customer:
        raise BillingError(
            409, "No billing account exists yet. Choose a paid plan first."
        )
    gateway = GATEWAY_FACTORY()
    return await gateway.create_portal_session(
        customer_id=customer, return_url=_portal_return_url()
    )


async def list_invoices(
    db: AsyncSession, tenant_id: UUID, limit: int = 50
) -> list[Invoice]:
    return list(
        (
            await db.execute(
                select(Invoice)
                .where(Invoice.tenant_id == tenant_id)
                .order_by(desc(Invoice.created_at))
                .limit(limit)
            )
        ).scalars()
    )


def invoice_view(invoice: Invoice) -> dict[str, Any]:
    return {
        "id": str(invoice.id),
        "number": invoice.number,
        "status": invoice.status,
        "currency": invoice.currency,
        "amount_due_cents": invoice.amount_due_cents,
        "amount_paid_cents": invoice.amount_paid_cents,
        "issued_at": _iso(invoice.issued_at),
        "period_start": _iso(invoice.period_start),
        "period_end": _iso(invoice.period_end),
        "hosted_invoice_url": invoice.hosted_invoice_url,
        "invoice_pdf_url": invoice.invoice_pdf_url,
    }
