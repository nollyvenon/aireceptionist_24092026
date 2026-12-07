"""Stripe billing for a workspace: checkout, plan changes, cancellation, the billing portal and webhooks.

Each workspace connects its own Stripe account under Settings > Providers. Every Stripe call uses that
account's secret key. Webhooks are checked against that account's webhook signing secret before anything
changes, and every change is limited to the workspace the webhook URL names. Plan prices are set by a
platform administrator in the plan_prices table.
"""

import asyncio
import logging
from datetime import datetime, timezone
from typing import Any
from uuid import UUID

import stripe
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import PlanEnum, PlanPrice, Subscription, Tenant
from app.services.clock import utc_now
from app.services.provider_credentials import load_provider_credentials
from app.services.provider_errors import ProviderNotConfiguredError

logger = logging.getLogger(__name__)

PAID_PLANS = (PlanEnum.PROFESSIONAL, PlanEnum.BUSINESS)
# Subscription states that mean the workspace already pays for a plan.
ACTIVE_STATES = ("active", "trialing", "past_due")
# Stripe subscription status -> the status we store.
STRIPE_STATUS = {
    "active": "active",
    "trialing": "trialing",
    "past_due": "past_due",
    "unpaid": "past_due",
    "canceled": "cancelled",
    "incomplete_expired": "cancelled",
}


class BillingError(Exception):
    """A billing step that cannot continue. The HTTP status and message go to the caller."""

    def __init__(self, status_code: int, detail: str) -> None:
        super().__init__(detail)
        self.status_code = status_code
        self.detail = detail


async def list_plan_prices(db: AsyncSession) -> list[PlanPrice]:
    result = await db.execute(select(PlanPrice).order_by(PlanPrice.plan))
    return list(result.scalars().all())


async def plan_price(db: AsyncSession, plan: str) -> PlanPrice:
    """The current price row for a paid plan. Checkout refuses a plan an administrator has not priced."""
    result = await db.execute(select(PlanPrice).where(PlanPrice.plan == plan))
    row = result.scalar_one_or_none()
    if row is None:
        raise BillingError(503, f"The price for the {plan} plan has not been set yet.")
    return row


async def _stripe_credentials(db: AsyncSession, tenant_id: UUID) -> dict[str, str]:
    try:
        credentials = await load_provider_credentials(db, tenant_id, "stripe")
    except ProviderNotConfiguredError as exc:
        raise BillingError(503, str(exc)) from exc
    if not credentials.get("webhook_secret"):
        raise BillingError(
            503,
            "Stripe needs a webhook signing secret. Save the Stripe credentials again under Settings > Providers.",
        )
    return credentials


async def _active_subscription(db: AsyncSession, tenant_id: UUID) -> Subscription | None:
    result = await db.execute(
        select(Subscription).where(
            Subscription.tenant_id == tenant_id,
            Subscription.status.in_(ACTIVE_STATES),
        )
    )
    return result.scalars().first()


# --- Stripe calls. Each is a plain function so tests can replace the network step. ---

def _create_customer(api_key: str, *, email: str, name: str, tenant_id: UUID) -> str:
    customer = stripe.Customer.create(
        api_key=api_key,
        email=email,
        name=name,
        metadata={"tenant_id": str(tenant_id)},
    )
    return str(customer["id"])


def _create_checkout_session(api_key: str, **params: Any) -> str:
    session = stripe.checkout.Session.create(api_key=api_key, **params)
    return str(session["url"])


def _retrieve_subscription(api_key: str, subscription_id: str) -> dict[str, Any]:
    return stripe.Subscription.retrieve(subscription_id, api_key=api_key)


def _modify_subscription(api_key: str, subscription_id: str, **params: Any) -> dict[str, Any]:
    return stripe.Subscription.modify(subscription_id, api_key=api_key, **params)


def _create_price(api_key: str, *, plan: str, amount_cents: int, currency: str) -> str:
    price = stripe.Price.create(
        api_key=api_key,
        currency=currency.lower(),
        unit_amount=amount_cents,
        recurring={"interval": "month"},
        product_data={"name": f"VoiceDesk AI {plan.capitalize()} plan"},
    )
    return str(price["id"])


def _create_portal_session(api_key: str, *, customer: str, return_url: str) -> str:
    session = stripe.billing_portal.Session.create(api_key=api_key, customer=customer, return_url=return_url)
    return str(session["url"])


async def _ensure_customer(db: AsyncSession, tenant: Tenant, api_key: str) -> str:
    if tenant.stripe_customer_id:
        return tenant.stripe_customer_id
    customer_id = await asyncio.to_thread(
        _create_customer, api_key, email=tenant.email, name=tenant.name, tenant_id=tenant.id
    )
    tenant.stripe_customer_id = customer_id
    await db.commit()
    return customer_id


# --- Checkout and plan changes ---------------------------------------------------------------

async def start_checkout(
    db: AsyncSession,
    tenant: Tenant,
    plan: str,
    *,
    success_url: str,
    cancel_url: str,
) -> str | None:
    """Start a purchase for a paid plan, or change an existing Stripe subscription to it.

    Returns the Stripe Checkout URL for a first purchase. Returns None when an existing subscription was
    changed in place, because nothing needs the member to visit Stripe.
    """
    if plan not in PAID_PLANS:
        raise BillingError(400, "Choose the professional or business plan.")
    price = await plan_price(db, plan)

    existing = await _active_subscription(db, tenant.id)
    if existing is not None:
        if not existing.stripe_subscription_id:
            raise BillingError(409, "This workspace already has an active subscription.")
        if existing.plan == plan:
            raise BillingError(409, f"This workspace is already on the {plan} plan.")
        await change_plan(db, tenant, existing, plan)
        return None

    credentials = await _stripe_credentials(db, tenant.id)
    api_key = credentials["secret_key"]
    customer_id = await _ensure_customer(db, tenant, api_key)

    metadata = {"tenant_id": str(tenant.id), "plan": plan}
    return await asyncio.to_thread(
        _create_checkout_session,
        api_key,
        mode="subscription",
        customer=customer_id,
        client_reference_id=str(tenant.id),
        line_items=[
            {
                "quantity": 1,
                "price_data": {
                    "currency": price.currency.lower(),
                    "unit_amount": price.amount_cents,
                    "recurring": {"interval": "month"},
                    "product_data": {"name": f"VoiceDesk AI {plan.capitalize()} plan"},
                },
            }
        ],
        metadata=metadata,
        subscription_data={"metadata": metadata},
        success_url=success_url,
        cancel_url=cancel_url,
    )


async def change_plan(db: AsyncSession, tenant: Tenant, subscription: Subscription, plan: str) -> None:
    """Move a Stripe subscription to another paid plan, prorated, and record the new plan."""
    price = await plan_price(db, plan)
    credentials = await _stripe_credentials(db, tenant.id)
    api_key = credentials["secret_key"]
    stripe_subscription_id = str(subscription.stripe_subscription_id)

    current = await asyncio.to_thread(_retrieve_subscription, api_key, stripe_subscription_id)
    item_id = str(current["items"]["data"][0]["id"])
    new_price_id = await asyncio.to_thread(
        _create_price,
        api_key,
        plan=plan,
        amount_cents=price.amount_cents,
        currency=price.currency,
    )
    await asyncio.to_thread(
        _modify_subscription,
        api_key,
        stripe_subscription_id,
        items=[{"id": item_id, "price": new_price_id}],
        proration_behavior="create_prorations",
        metadata={"tenant_id": str(tenant.id), "plan": plan},
    )
    subscription.plan = plan
    subscription.amount_monthly = price.amount_cents / 100
    subscription.currency = price.currency.upper()
    tenant.plan = plan
    await db.commit()


async def cancel_subscription(db: AsyncSession, tenant: Tenant, subscription: Subscription) -> str:
    """Cancel at the end of the paid period. Returns the status recorded for the workspace."""
    if not subscription.stripe_subscription_id:
        subscription.status = "cancelled"
        subscription.cancelled_at = utc_now()
        tenant.plan = PlanEnum.STARTER
        await db.commit()
        return "cancelled"

    credentials = await _stripe_credentials(db, tenant.id)
    await asyncio.to_thread(
        _modify_subscription,
        credentials["secret_key"],
        str(subscription.stripe_subscription_id),
        cancel_at_period_end=True,
    )
    subscription.cancelled_at = utc_now()
    await db.commit()
    return "cancellation_scheduled"


async def billing_portal_url(db: AsyncSession, tenant: Tenant, return_url: str) -> str:
    """The Stripe billing portal, where invoices, payment methods and cancellation are managed."""
    if not tenant.stripe_customer_id:
        raise BillingError(409, "This workspace has no billing account yet. Choose a plan first.")
    credentials = await _stripe_credentials(db, tenant.id)
    return await asyncio.to_thread(
        _create_portal_session,
        credentials["secret_key"],
        customer=tenant.stripe_customer_id,
        return_url=return_url,
    )


# --- Webhooks ---------------------------------------------------------------------------------

def verify_webhook(secret: str, payload: bytes, signature_header: str) -> dict[str, Any]:
    """Return the event if Stripe signed it with this workspace's secret. Anything else is refused."""
    if not signature_header:
        raise BillingError(400, "Missing Stripe signature")
    try:
        event = stripe.Webhook.construct_event(payload, signature_header, secret)
    except (ValueError, stripe.error.SignatureVerificationError) as exc:
        logger.warning("Rejected a Stripe webhook with an invalid signature")
        raise BillingError(400, "Invalid Stripe signature") from exc
    return event


def _as_datetime(unix_seconds: Any) -> datetime | None:
    if unix_seconds is None:
        return None
    return datetime.fromtimestamp(int(unix_seconds), tz=timezone.utc).replace(tzinfo=None)


async def _subscription_for(db: AsyncSession, tenant_id: UUID, stripe_subscription_id: str) -> Subscription | None:
    result = await db.execute(
        select(Subscription).where(
            Subscription.tenant_id == tenant_id,
            Subscription.stripe_subscription_id == stripe_subscription_id,
        )
    )
    return result.scalar_one_or_none()


async def apply_event(db: AsyncSession, tenant: Tenant, event: dict[str, Any]) -> bool:
    """Apply one verified Stripe event to this workspace. Returns False for event types we do not use."""
    kind = event["type"]
    obj = event["data"]["object"]

    if kind == "checkout.session.completed":
        metadata = obj.get("metadata") or {}
        if metadata.get("tenant_id") != str(tenant.id):
            logger.warning("Ignored a checkout event that names another workspace")
            return False
        plan = metadata.get("plan")
        if plan not in PAID_PLANS:
            return False
        price = await plan_price(db, plan)
        stripe_subscription_id = str(obj["subscription"])
        subscription = await _subscription_for(db, tenant.id, stripe_subscription_id)
        if subscription is None:
            subscription = Subscription(tenant_id=tenant.id, stripe_subscription_id=stripe_subscription_id)
            db.add(subscription)
        subscription.plan = plan
        subscription.status = "active"
        subscription.amount_monthly = price.amount_cents / 100
        subscription.currency = price.currency.upper()
        subscription.cancelled_at = None
        tenant.plan = plan
        tenant.stripe_customer_id = str(obj["customer"])
        await db.commit()
        return True

    if kind in ("customer.subscription.updated", "customer.subscription.deleted"):
        subscription = await _subscription_for(db, tenant.id, str(obj["id"]))
        if subscription is None:
            return False
        if kind == "customer.subscription.deleted":
            status = "cancelled"
        else:
            status = STRIPE_STATUS.get(str(obj.get("status")), subscription.status)
        subscription.status = status
        subscription.billing_cycle_start = _as_datetime(obj.get("current_period_start")) or subscription.billing_cycle_start
        subscription.billing_cycle_end = _as_datetime(obj.get("current_period_end")) or subscription.billing_cycle_end
        if status == "cancelled":
            subscription.cancelled_at = utc_now()
            tenant.plan = PlanEnum.STARTER
        await db.commit()
        return True

    return False


async def handle_webhook(db: AsyncSession, tenant_id: UUID, payload: bytes, signature_header: str) -> bool:
    """Verify and apply one webhook for the workspace in the URL. Returns whether anything changed."""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise BillingError(404, "Workspace not found")
    credentials = await _stripe_credentials(db, tenant_id)
    event = verify_webhook(credentials["webhook_secret"], payload, signature_header)
    return await apply_event(db, tenant, event)
