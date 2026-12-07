"""Domain events for outbound webhooks and notification channels.

When a business change happens, its caller stages the event with stage_event(). Staging adds one
IntegrationDelivery row and one background job per destination to the caller's transaction, and the
caller's commit writes them with the change. If the change rolls back, no event is sent. A worker
then sends each delivery with its own retry policy (see jobs.py).

The payload is frozen at staging time. A later edit to the record does not change an event that has
already happened.
"""

import uuid
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    IntegrationDelivery,
    IntegrationStatusEnum,
    OutboundWebhookEndpoint,
)
from app.services.clock import utc_now
from app.services.integrations.catalog import (
    DESTINATION_WEBHOOK,
    NOTIFICATION_PROVIDERS,
    TEST_EVENT,
)
from app.services.integrations.connections import list_connections
from app.services.jobs import stage_job

DELIVER_JOB_KIND = "integrations.deliver"
DELIVERY_PENDING = "pending"


def build_envelope(
    *, event_type: str, tenant_id: UUID, data: dict[str, Any], moment: datetime
) -> dict:
    """The JSON body every destination receives for one event."""
    return {
        "id": str(uuid.uuid4()),
        "type": event_type,
        "created_at": moment.replace(microsecond=0).isoformat() + "Z",
        "tenant_id": str(tenant_id),
        "data": data,
    }


async def stage_delivery(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    destination_kind: str,
    destination_id: str,
    envelope: dict,
) -> IntegrationDelivery:
    """Stage one delivery and its job. The caller commits."""
    delivery_id = uuid.uuid4()
    delivery = IntegrationDelivery(
        id=delivery_id,
        tenant_id=tenant_id,
        destination_kind=destination_kind,
        destination_id=destination_id,
        event_id=UUID(envelope["id"]),
        event_type=envelope["type"],
        payload=envelope,
        status=DELIVERY_PENDING,
        attempts=0,
        idempotency_key=f"integration-delivery:{delivery_id}",
        created_at=utc_now(),
    )
    db.add(delivery)
    stage_job(
        db,
        tenant_id=tenant_id,
        kind=DELIVER_JOB_KIND,
        payload={"delivery_id": str(delivery_id)},
        idempotency_key=delivery.idempotency_key,
    )
    return delivery


async def stage_event(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    event_type: str,
    data: dict[str, Any],
    moment: datetime | None = None,
) -> int:
    """Stage the event for every active endpoint subscribed to it and every notification channel that chose it.

    Returns the number of deliveries staged. The caller commits.
    """
    when = moment or utc_now()
    envelope = build_envelope(
        event_type=event_type, tenant_id=tenant_id, data=data, moment=when
    )
    endpoints = (
        (
            await db.execute(
                select(OutboundWebhookEndpoint).where(
                    OutboundWebhookEndpoint.tenant_id == tenant_id,
                    OutboundWebhookEndpoint.is_active.is_(True),
                    OutboundWebhookEndpoint.events.any(event_type),
                )
            )
        )
        .scalars()
        .all()
    )
    staged = 0
    for endpoint in endpoints:
        await stage_delivery(
            db,
            tenant_id=tenant_id,
            destination_kind=DESTINATION_WEBHOOK,
            destination_id=str(endpoint.id),
            envelope=envelope,
        )
        staged += 1
    for connection in await list_connections(db, tenant_id):
        if (
            connection.provider not in NOTIFICATION_PROVIDERS
            or connection.status != IntegrationStatusEnum.CONNECTED
        ):
            continue
        if event_type not in (connection.settings or {}).get("events", []):
            continue
        await stage_delivery(
            db,
            tenant_id=tenant_id,
            destination_kind=connection.provider,
            destination_id=connection.provider,
            envelope=envelope,
        )
        staged += 1
    return staged


async def stage_test_delivery(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    destination_kind: str,
    destination_id: str,
) -> IntegrationDelivery:
    """Stage a test ping to one named destination, whatever its subscriptions. The caller commits."""
    envelope = build_envelope(
        event_type=TEST_EVENT,
        tenant_id=tenant_id,
        data={"message": "This is a test delivery from VoiceDesk AI."},
        moment=utc_now(),
    )
    return await stage_delivery(
        db,
        tenant_id=tenant_id,
        destination_kind=destination_kind,
        destination_id=destination_id,
        envelope=envelope,
    )
