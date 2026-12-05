"""Stripe webhook intake: signature check, idempotent recording and dispatch.

Each delivery is applied at most once. Its event id is recorded in the same transaction as the change it
makes, so a failed handler rolls both back and Stripe's retry applies the event cleanly. Two deliveries
of the same event that race are serialised by the unique event id: the second one records nothing.
"""

from __future__ import annotations

import hashlib
import hmac
import json
from typing import Any

from sqlalchemy import update
from sqlalchemy.dialects.postgresql import insert as pg_insert
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import BillingWebhookEvent
from app.services.billing import sync
from app.services.billing.columns import assign

SIGNATURE_TOLERANCE_SECONDS = 300
DUPLICATE = "duplicate"
IGNORED = "ignored"
IGNORED_MODE_MISMATCH = "ignored_mode_mismatch"

CHECKOUT_COMPLETED = "checkout.session.completed"
SUBSCRIPTION_EVENTS = frozenset(
    {
        "customer.subscription.created",
        "customer.subscription.updated",
        "customer.subscription.deleted",
    }
)
INVOICE_EVENTS = frozenset(
    {"invoice.finalized", "invoice.paid", "invoice.payment_failed", "invoice.voided"}
)


class WebhookSignatureError(Exception):
    """The Stripe-Signature header is missing, malformed, outside the tolerance, or does not match."""


class MalformedEventError(Exception):
    """The body is not a Stripe event object."""


def verify_signature(
    payload: bytes,
    header: str | None,
    secret: str,
    *,
    now: float,
    tolerance: int = SIGNATURE_TOLERANCE_SECONDS,
) -> None:
    """Check Stripe's v1 signature: HMAC-SHA256 of "<t>.<payload>" with the endpoint secret.

    Any one matching v1 signature is accepted, because Stripe sends several while a secret rolls.
    The comparison is constant time, and a timestamp outside the tolerance is refused to stop replays.
    """
    if not header or not secret:
        raise WebhookSignatureError(
            "The signature header or the signing secret is missing."
        )
    timestamp: str | None = None
    signatures: list[str] = []
    for part in header.split(","):
        key, separator, value = part.strip().partition("=")
        if not separator:
            continue
        if key == "t":
            timestamp = value
        elif key == "v1":
            signatures.append(value)
    if timestamp is None or not timestamp.isdigit() or not signatures:
        raise WebhookSignatureError("The signature header is malformed.")
    if abs(now - int(timestamp)) > tolerance:
        raise WebhookSignatureError("The signature timestamp is outside the tolerance.")

    expected = hmac.new(
        secret.encode("utf-8"),
        f"{timestamp}.".encode("utf-8") + payload,
        hashlib.sha256,
    )
    if not any(
        hmac.compare_digest(expected.hexdigest(), candidate) for candidate in signatures
    ):
        raise WebhookSignatureError("The signature does not match the payload.")


def parse_event(payload: bytes) -> dict[str, Any]:
    try:
        event = json.loads(payload)
    except (ValueError, UnicodeDecodeError) as exc:
        raise MalformedEventError("The body is not JSON.") from exc
    data = event.get("data") if isinstance(event, dict) else None
    if (
        not isinstance(event, dict)
        or not isinstance(event.get("id"), str)
        or not isinstance(event.get("type"), str)
        or not isinstance(data, dict)
        or not isinstance(data.get("object"), dict)
    ):
        raise MalformedEventError("The body is not a Stripe event.")
    return event


def _platform_is_live() -> bool:
    return settings.STRIPE_SECRET_KEY.strip().startswith("sk_live_")


async def _dispatch(db: AsyncSession, event: dict[str, Any]) -> str:
    """Apply one event. Raises TenantNotLinked when the workspace is not known yet, so the event is retried."""
    if bool(event.get("livemode")) != _platform_is_live():
        return IGNORED_MODE_MISMATCH

    kind = str(event["type"])
    obj: dict[str, Any] = event["data"]["object"]
    event_at = sync.naive_utc_from_unix(event.get("created"))

    if kind == CHECKOUT_COMPLETED:
        if obj.get("mode") != "subscription":
            return IGNORED
        tenant = await sync.tenant_for(db, obj)
        customer = sync.customer_id(obj)
        if customer and not tenant.stripe_customer_id:
            assign(tenant, stripe_customer_id=customer)
        return "checkout_linked"

    if kind in SUBSCRIPTION_EVENTS:
        tenant = await sync.tenant_for(db, obj)
        outcome = await sync.apply_subscription(db, tenant, obj, event_at)
        return "subscription_synced" if outcome == sync.SYNCED else "subscription_stale"

    if kind in INVOICE_EVENTS:
        tenant = await sync.tenant_for(db, obj)
        await sync.apply_invoice(db, tenant, obj)
        return "invoice_synced"

    return IGNORED


async def record_and_apply(db: AsyncSession, event: dict[str, Any]) -> str:
    """Record the event id and apply the event, in the caller's transaction. Returns the outcome.

    The caller commits on success. On any exception the caller rolls back, which also removes the
    recorded id, so the retry is applied from the start.
    """
    recorded = (
        await db.execute(
            pg_insert(BillingWebhookEvent)
            .values(
                stripe_event_id=event["id"],
                event_type=event["type"],
                livemode=bool(event.get("livemode")),
                outcome="received",
            )
            .on_conflict_do_nothing(index_elements=["stripe_event_id"])
            .returning(BillingWebhookEvent.id)
        )
    ).scalar_one_or_none()
    if recorded is None:
        return DUPLICATE

    outcome = await _dispatch(db, event)
    await db.execute(
        update(BillingWebhookEvent)
        .where(BillingWebhookEvent.id == recorded)
        .values(outcome=outcome)
    )
    return outcome
