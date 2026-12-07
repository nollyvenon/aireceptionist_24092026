"""Mirror Stripe subscription and invoice objects into the local tables.

A subscription write is the whole state Stripe reported, so applying the same object twice, or two
objects in either order, converges on the newest state. A webhook carries its Stripe event time, and an
event older than the state already applied is ignored. A response from an API call carries no event
time and is always applied.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import datetime, timezone
from typing import Any, cast
from uuid import UUID

from sqlalchemy import desc, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Invoice, Subscription, Tenant
from app.services.billing.columns import assign
from app.services.billing.plans import DEFAULT_PLAN, plan_for_price_id
from app.services.clock import utc_now

ACTIVE_STATUSES: tuple[str, ...] = ("active", "trialing", "past_due")
SYNCED = "synced"
STALE = "stale"

# Stripe statuses that the local schema names differently.
_LOCAL_STATUS = {
    "canceled": "cancelled",
    "incomplete_expired": "cancelled",
    "unpaid": "past_due",
}


class TenantNotLinked(Exception):
    """A Stripe object names a workspace this platform cannot find yet. The webhook is answered with a retry."""


def naive_utc_from_unix(value: Any) -> datetime | None:
    if value is None:
        return None
    return datetime.fromtimestamp(int(value), tz=timezone.utc).replace(tzinfo=None)


def local_status(stripe_status: str) -> str:
    return _LOCAL_STATUS.get(stripe_status, stripe_status)


def as_mapping(value: object) -> Mapping[str, Any]:
    """A Stripe sub-object as a mapping. A payload that omits it, or sends another type, gives an empty one."""
    return value if isinstance(value, Mapping) else {}


def customer_id(obj: Mapping[str, Any]) -> str | None:
    customer = obj.get("customer")
    if isinstance(customer, Mapping):
        customer = customer.get("id")
    return str(customer) if customer else None


async def tenant_for(db: AsyncSession, obj: Mapping[str, Any]) -> Tenant:
    """The workspace for a Stripe object: metadata.tenant_id first, then the Stripe customer id."""
    raw_tenant = as_mapping(obj.get("metadata")).get("tenant_id")
    tenant: Tenant | None = None
    if raw_tenant:
        try:
            tenant = await db.get(Tenant, UUID(str(raw_tenant)))
        except ValueError:
            tenant = None
    if tenant is None:
        customer = customer_id(obj)
        if customer:
            tenant = (
                await db.execute(
                    select(Tenant).where(Tenant.stripe_customer_id == customer)
                )
            ).scalar_one_or_none()
    if tenant is None:
        raise TenantNotLinked("No workspace is linked to this Stripe object yet.")
    return tenant


async def latest_stripe_subscription(
    db: AsyncSession, tenant_id: UUID
) -> Subscription | None:
    """The workspace's subscription row that Stripe manages, or None when there is none."""
    return (
        await db.execute(
            select(Subscription)
            .where(
                Subscription.tenant_id == tenant_id,
                Subscription.stripe_subscription_id.is_not(None),
            )
            .order_by(desc(Subscription.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()


async def _row_for(
    db: AsyncSession, tenant: Tenant, subscription_id: str
) -> Subscription:
    """The row for this Stripe subscription. A local row with no Stripe id is adopted, else a new row is added."""
    row = (
        await db.execute(
            select(Subscription).where(
                Subscription.stripe_subscription_id == subscription_id
            )
        )
    ).scalar_one_or_none()
    if row is not None:
        return row
    local_only = (
        await db.execute(
            select(Subscription)
            .where(
                Subscription.tenant_id == tenant.id,
                Subscription.stripe_subscription_id.is_(None),
            )
            .order_by(desc(Subscription.created_at))
            .limit(1)
        )
    ).scalar_one_or_none()
    if local_only is not None:
        return local_only
    tenant_plan = cast("str | None", tenant.plan)
    row = Subscription(tenant_id=tenant.id, plan=tenant_plan or DEFAULT_PLAN)
    db.add(row)
    # Flush now, so a lookup later in the same transaction sees this row instead of adding a second one.
    await db.flush()
    return row


async def apply_subscription(
    db: AsyncSession,
    tenant: Tenant,
    obj: Mapping[str, Any],
    event_at: datetime | None,
) -> str:
    """Write a Stripe subscription's state to the workspace. Returns STALE when a newer state is already held."""
    subscription_id = str(obj["id"])
    row = await _row_for(db, tenant, subscription_id)
    stored_event_at = cast("datetime | None", row.stripe_event_at)
    if (
        event_at is not None
        and stored_event_at is not None
        and event_at < stored_event_at
    ):
        return STALE

    items = as_mapping(obj.get("items")).get("data")
    first_item = items[0] if isinstance(items, list) and items else None
    item = as_mapping(first_item)
    price = as_mapping(item.get("price"))
    price_id = str(price["id"]) if price.get("id") else None
    plan = plan_for_price_id(price_id or "")
    status = local_status(str(obj.get("status") or ""))

    assign(
        row,
        stripe_subscription_id=subscription_id,
        stripe_subscription_item_id=str(item["id"]) if item.get("id") else None,
        stripe_price_id=price_id,
        status=status,
        billing_cycle_start=naive_utc_from_unix(obj.get("current_period_start")),
        billing_cycle_end=naive_utc_from_unix(obj.get("current_period_end")),
        cancel_at_period_end=bool(obj.get("cancel_at_period_end")),
    )
    unit_amount = price.get("unit_amount")
    if isinstance(unit_amount, int):
        assign(row, amount_monthly=unit_amount / 100)
    if price.get("currency"):
        assign(row, currency=str(price["currency"]).upper()[:3])
    customer = customer_id(obj)
    if customer:
        assign(tenant, stripe_customer_id=customer)

    if status == "cancelled":
        cancelled_at = cast("datetime | None", row.cancelled_at)
        assign(row, cancelled_at=cancelled_at or utc_now())
        if plan is not None:
            assign(row, plan=plan.key)
        assign(tenant, plan=DEFAULT_PLAN)
    else:
        assign(row, cancelled_at=None)
        if plan is not None:
            assign(row, plan=plan.key)
            assign(tenant, plan=plan.key)

    if event_at is not None:
        assign(row, stripe_event_at=event_at)
    return SYNCED


async def apply_invoice(
    db: AsyncSession, tenant: Tenant, obj: Mapping[str, Any]
) -> str:
    """Mirror a Stripe invoice. Each invoice is one row, updated in place as its status changes."""
    invoice_id = str(obj["id"])
    row = (
        await db.execute(select(Invoice).where(Invoice.stripe_invoice_id == invoice_id))
    ).scalar_one_or_none()
    if row is None:
        row = Invoice(
            tenant_id=tenant.id,
            stripe_invoice_id=invoice_id,
            status="draft",
            currency="USD",
            amount_due_cents=0,
            amount_paid_cents=0,
        )
        db.add(row)

    assign(
        row,
        number=str(obj["number"]) if obj.get("number") else None,
        status=str(obj.get("status") or "draft")[:30],
        currency=str(obj.get("currency") or "usd").upper()[:3],
        amount_due_cents=int(obj.get("amount_due") or 0),
        amount_paid_cents=int(obj.get("amount_paid") or 0),
        period_start=naive_utc_from_unix(obj.get("period_start")),
        period_end=naive_utc_from_unix(obj.get("period_end")),
        issued_at=naive_utc_from_unix(obj.get("created")),
        hosted_invoice_url=obj.get("hosted_invoice_url") or None,
        invoice_pdf_url=obj.get("invoice_pdf") or None,
    )

    subscription_ref: Any = obj.get("subscription")
    if isinstance(subscription_ref, Mapping):
        subscription_ref = subscription_ref.get("id")
    local: Subscription | None = None
    if subscription_ref:
        local = (
            await db.execute(
                select(Subscription).where(
                    Subscription.stripe_subscription_id == str(subscription_ref)
                )
            )
        ).scalar_one_or_none()
    assign(row, subscription_id=local.id if local is not None else None)
    return SYNCED
