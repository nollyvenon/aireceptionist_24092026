"""Background jobs for integrations: event delivery, calendar booking and CRM contact sync.

The worker runs these through the durable job queue. Each handler either finishes its work and commits,
or raises an IntegrationError whose `retryable` flag tells the queue whether to try again. Permanent
failures (a rejected URL, a revoked authorization, a deleted record) are recorded on the row they belong
to and are not retried, so they never block the queue.
"""

import json
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Appointment,
    AppointmentStatusEnum,
    BackgroundJob,
    IntegrationConnection,
    IntegrationDelivery,
    IntegrationStatusEnum,
    JobStatusEnum,
    OutboundWebhookEndpoint,
)
from app.services.clock import utc_now
from app.services.integrations import calendar as calendar_api
from app.services.integrations.calendar import BookingEvent
from app.services.integrations.catalog import (
    CRM_PROVIDERS,
    DESTINATION_WEBHOOK,
    NOTIFICATION_PROVIDERS,
    get_integration,
)
from app.services.integrations.connections import (
    call_with_access,
    calendar_connection,
    find_connection,
    open_secrets,
    webhook_url_of,
)
from app.services.integrations.crm_sync import EPOCH, run_sync
from app.services.integrations.events import DELIVER_JOB_KIND, DELIVERY_PENDING
from app.services.integrations.notifications import post_notification
from app.services.integrations.transport import (
    IntegrationError,
    RemoteNotFoundError,
    send,
)
from app.services.integrations.webhooks import (
    DELIVERY_HEADER,
    EVENT_HEADER,
    SIGNATURE_HEADER,
    EndpointUrlError,
    sign,
    validate_endpoint_url,
)
from app.services.jobs import register_job, stage_job

CALENDAR_JOB_KIND = "integrations.calendar_sync"
CRM_JOB_KIND = "integrations.crm_sync"
CRM_SYNC_INTERVAL = timedelta(hours=1)
DELIVERY_SUCCEEDED = "delivered"
DELIVERY_RETRYING = "retrying"
DELIVERY_DEAD = "dead"
SUCCESS_CODES = tuple(range(200, 300))
DELETED_DESTINATION_MESSAGE = (
    "The destination was removed or paused before this event was sent."
)
MAX_ERROR_CHARACTERS = 500


def _iso(moment: datetime | None) -> str | None:
    return moment.replace(microsecond=0).isoformat() if moment is not None else None


def _parse(value: object) -> datetime | None:
    if not isinstance(value, str) or not value:
        return None
    return datetime.fromisoformat(value)


# ---------------------------------------------------------------- event delivery


async def _send_webhook(db: AsyncSession, delivery: IntegrationDelivery) -> int:
    endpoint = await db.get(OutboundWebhookEndpoint, UUID(delivery.destination_id))
    if (
        endpoint is None
        or endpoint.tenant_id != delivery.tenant_id
        or not endpoint.is_active
    ):
        raise IntegrationError(DELETED_DESTINATION_MESSAGE, retryable=False)
    secrets = open_secrets(endpoint.encrypted_secrets)
    try:
        url, _ = validate_endpoint_url(secrets["url"])
    except EndpointUrlError as exc:
        # Checked again at send time, so a host that now resolves to an internal address is refused.
        raise IntegrationError(str(exc), retryable=False) from exc
    body = json.dumps(delivery.payload, separators=(",", ":"), sort_keys=True).encode(
        "utf-8"
    )
    timestamp = int(utc_now().replace(tzinfo=timezone.utc).timestamp())
    headers = {
        "Content-Type": "application/json",
        EVENT_HEADER: delivery.event_type,
        DELIVERY_HEADER: str(delivery.id),
        SIGNATURE_HEADER: sign(secrets["secret"], body, timestamp),
    }
    response = await send(
        "POST", url, expected=SUCCESS_CODES, headers=headers, content=body
    )
    return response.status_code


async def _send_notification(db: AsyncSession, delivery: IntegrationDelivery) -> int:
    connection = await find_connection(
        db, delivery.tenant_id, delivery.destination_kind
    )
    if connection is None or connection.status != IntegrationStatusEnum.CONNECTED:
        raise IntegrationError(
            f"{get_integration(delivery.destination_kind).label} is no longer connected.",
            retryable=False,
        )
    return await post_notification(
        delivery.destination_kind, webhook_url_of(connection), delivery.payload
    )


async def deliver(db: AsyncSession, job: BackgroundJob) -> None:
    """Send one delivery. Transient failures are retried by the queue; the outcome is recorded either way."""
    # Job attributes are read into locals first: a rollback elsewhere in the queue expires them.
    tenant_id = job.tenant_id
    attempts = job.attempts
    max_attempts = job.max_attempts
    delivery = await db.get(IntegrationDelivery, UUID(job.payload["delivery_id"]))
    if (
        delivery is None
        or delivery.tenant_id != tenant_id
        or delivery.status not in (DELIVERY_PENDING, DELIVERY_RETRYING)
    ):
        return
    delivery.attempts = attempts
    try:
        if delivery.destination_kind == DESTINATION_WEBHOOK:
            response_status = await _send_webhook(db, delivery)
        elif delivery.destination_kind in NOTIFICATION_PROVIDERS:
            response_status = await _send_notification(db, delivery)
        else:
            raise IntegrationError(
                "The destination is not recognised.", retryable=False
            )
    except IntegrationError as exc:
        will_retry = exc.retryable and attempts < max_attempts
        delivery.status = DELIVERY_RETRYING if will_retry else DELIVERY_DEAD
        delivery.response_status = exc.status_code
        delivery.last_error = str(exc)[:MAX_ERROR_CHARACTERS]
        await db.commit()
        if will_retry:
            raise
        return

    delivery.status = DELIVERY_SUCCEEDED
    delivery.response_status = response_status
    delivery.last_error = None
    delivery.delivered_at = utc_now()
    await db.commit()


# ---------------------------------------------------------------- calendar booking


def _booking_event(appointment: Appointment) -> BookingEvent:
    return BookingEvent(
        appointment_id=str(appointment.id),
        title=appointment.title,
        description=appointment.description,
        start_local=appointment.start_time,
        end_local=appointment.end_time,
        timezone_name=appointment.timezone or "UTC",
    )


async def _book_or_update(
    db: AsyncSession, connection: IntegrationConnection, appointment: Appointment
) -> None:
    provider = connection.provider
    event = _booking_event(appointment)
    if appointment.calendar_event_id and appointment.calendar_provider == provider:
        try:
            await call_with_access(
                db,
                connection,
                lambda access: calendar_api.update_event(
                    provider, access.access_token, appointment.calendar_event_id, event
                ),
            )
            return
        except RemoteNotFoundError:
            # Someone deleted the event in the calendar. Book it again.
            pass
    remote_id = await call_with_access(
        db,
        connection,
        lambda access: calendar_api.create_event(provider, access.access_token, event),
    )
    appointment.calendar_provider = provider
    appointment.calendar_event_id = remote_id


async def _remove(
    db: AsyncSession, connection: IntegrationConnection, appointment: Appointment
) -> None:
    provider = connection.provider
    remote_id = appointment.calendar_event_id
    await call_with_access(
        db,
        connection,
        lambda access: calendar_api.delete_event(
            provider, access.access_token, remote_id
        ),
    )
    appointment.calendar_event_id = None
    appointment.calendar_provider = None


def stage_calendar_removal(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    provider: str,
    event_id: str,
    appointment_id: UUID,
) -> None:
    """Queue removal of an event whose appointment row is being deleted. The caller commits."""
    stage_job(
        db,
        tenant_id=tenant_id,
        kind=CALENDAR_JOB_KIND,
        payload={
            "appointment_id": str(appointment_id),
            "remove": {"provider": provider, "event_id": event_id},
        },
        idempotency_key=f"{CALENDAR_JOB_KIND}:{uuid4()}",
    )


async def _remove_detached_event(
    db: AsyncSession, tenant_id: UUID, removal: dict
) -> None:
    """Delete the event of an appointment that no longer exists. Only the calendar it was booked on can remove it."""
    provider = removal["provider"]
    event_id = removal["event_id"]
    connection = await calendar_connection(db, tenant_id)
    if connection is None or connection.provider != provider:
        return
    try:
        await call_with_access(
            db,
            connection,
            lambda access: calendar_api.delete_event(
                provider, access.access_token, event_id
            ),
        )
    except IntegrationError as exc:
        await db.rollback()
        if exc.retryable:
            raise
        refreshed = await find_connection(db, tenant_id, provider)
        if refreshed is not None:
            refreshed.last_error = str(exc)[:MAX_ERROR_CHARACTERS]
            await db.commit()
        return
    await db.commit()


async def calendar_sync(db: AsyncSession, job: BackgroundJob) -> None:
    """Make the calendar match one appointment: book or move it, or remove it when cancelled."""
    tenant_id = job.tenant_id
    removal = job.payload.get("remove")
    if removal:
        await _remove_detached_event(db, tenant_id, removal)
        return
    appointment_id = UUID(job.payload["appointment_id"])
    # The row lock serializes jobs for one appointment, so two edits never book the same event twice.
    appointment = (
        await db.execute(
            select(Appointment)
            .where(Appointment.id == appointment_id, Appointment.tenant_id == tenant_id)
            .with_for_update()
        )
    ).scalar_one_or_none()
    if appointment is None:
        return
    connection = await calendar_connection(db, tenant_id)
    provider = connection.provider if connection is not None else None
    try:
        if (
            appointment.status == AppointmentStatusEnum.CANCELLED
            or appointment.start_time is None
        ):
            # A cancelled booking is removed from the calendar it lives on. A request with no time has no event.
            if (
                appointment.calendar_event_id
                and connection is not None
                and provider == appointment.calendar_provider
            ):
                await _remove(db, connection, appointment)
        elif connection is not None:
            await _book_or_update(db, connection, appointment)
    except IntegrationError as exc:
        await db.rollback()
        if exc.retryable:
            raise
        if provider is not None:
            refreshed = await find_connection(db, tenant_id, provider)
            if refreshed is not None:
                refreshed.last_error = str(exc)[:MAX_ERROR_CHARACTERS]
                await db.commit()
        return
    await db.commit()


def stage_calendar_sync(
    db: AsyncSession, *, tenant_id: UUID, appointment_id: UUID
) -> None:
    """Queue one calendar update for an appointment, in the caller's transaction. The caller commits."""
    stage_job(
        db,
        tenant_id=tenant_id,
        kind=CALENDAR_JOB_KIND,
        payload={"appointment_id": str(appointment_id)},
        idempotency_key=f"{CALENDAR_JOB_KIND}:{uuid4()}",
    )


# ---------------------------------------------------------------- CRM contact sync


def stage_crm_sync(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    provider: str,
    since: datetime | None,
    window_end: datetime | None = None,
    pull_since: datetime | None = None,
    push_since: datetime | None = None,
    resumed: bool = False,
) -> None:
    """Queue a CRM sync pass. The caller commits. A resumed pass carries its own cursors."""
    payload = {
        "provider": provider,
        "pull_since": _iso(pull_since if resumed else since),
        "push_since": _iso(push_since if resumed else since),
        "window_end": _iso(window_end),
        "resumed": resumed,
    }
    stage_job(
        db,
        tenant_id=tenant_id,
        kind=CRM_JOB_KIND,
        payload=payload,
        idempotency_key=f"{CRM_JOB_KIND}:{uuid4()}",
    )


async def crm_sync_in_flight(db: AsyncSession, tenant_id: UUID, provider: str) -> bool:
    """True when a sync for this provider is already queued or running for the workspace."""
    result = await db.execute(
        select(BackgroundJob.id)
        .where(
            BackgroundJob.tenant_id == tenant_id,
            BackgroundJob.kind == CRM_JOB_KIND,
            BackgroundJob.status.in_([JobStatusEnum.QUEUED, JobStatusEnum.RUNNING]),
            BackgroundJob.payload["provider"].astext == provider,
        )
        .limit(1)
    )
    return result.first() is not None


async def crm_sync(db: AsyncSession, job: BackgroundJob) -> None:
    """Run one bounded sync pass. If the pass stops early, the rest is queued and the window end is kept."""
    tenant_id = job.tenant_id
    provider = job.payload["provider"]
    connection = await find_connection(db, tenant_id, provider)
    if connection is None or connection.status != IntegrationStatusEnum.CONNECTED:
        return
    resumed = bool(job.payload.get("resumed"))
    window_end = _parse(job.payload.get("window_end")) or utc_now()
    base = connection.last_synced_at or EPOCH
    if resumed:
        pull_since = _parse(job.payload.get("pull_since"))
        push_since = _parse(job.payload.get("push_since"))
    else:
        pull_since = base
        push_since = base
    try:
        outcome = await run_sync(
            db, connection, pull_since=pull_since, push_since=push_since
        )
    except IntegrationError as exc:
        await db.rollback()
        if exc.retryable:
            raise
        refreshed = await find_connection(db, tenant_id, provider)
        if refreshed is not None:
            refreshed.last_error = str(exc)[:MAX_ERROR_CHARACTERS]
            await db.commit()
        return

    connection = await find_connection(db, tenant_id, provider)
    if connection is None:
        return
    if outcome.complete:
        connection.last_synced_at = window_end
        connection.last_error = None
        await db.commit()
        return
    stage_crm_sync(
        db,
        tenant_id=tenant_id,
        provider=provider,
        since=None,
        window_end=window_end,
        pull_since=outcome.pull_resume,
        push_since=outcome.push_resume,
        resumed=True,
    )
    await db.commit()


async def enqueue_due_crm_syncs(db: AsyncSession, now: datetime) -> int:
    """Queue a sync for every connected CRM whose last sync is older than the interval and has none in flight."""
    result = await db.execute(
        select(IntegrationConnection).where(
            IntegrationConnection.provider.in_(CRM_PROVIDERS),
            IntegrationConnection.status == IntegrationStatusEnum.CONNECTED,
        )
    )
    queued = 0
    for connection in result.scalars().all():
        if (
            connection.last_synced_at is not None
            and connection.last_synced_at > now - CRM_SYNC_INTERVAL
        ):
            continue
        if await crm_sync_in_flight(db, connection.tenant_id, connection.provider):
            continue
        stage_crm_sync(
            db,
            tenant_id=connection.tenant_id,
            provider=connection.provider,
            since=connection.last_synced_at or EPOCH,
        )
        queued += 1
    await db.commit()
    return queued


register_job(DELIVER_JOB_KIND, deliver)
register_job(CALENDAR_JOB_KIND, calendar_sync)
register_job(CRM_JOB_KIND, crm_sync)
