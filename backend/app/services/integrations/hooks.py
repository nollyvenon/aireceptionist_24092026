"""Hooks the core routes call when an appointment or contact changes.

Each hook stages its work in the caller's transaction and returns. The caller's existing commit writes the
change, its events and its calendar update together. A hook never commits, so a failed request leaves nothing
behind.
"""

from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession


from app.models.models import Appointment, Contact
from app.services.integrations.catalog import (
    EVENT_APPOINTMENT_UPDATED,
    EVENT_CONTACT_CREATED,
)
from app.services.integrations.connections import calendar_connection
from app.services.integrations.events import stage_event
from app.services.integrations.jobs import stage_calendar_sync, stage_calendar_removal

UNKNOWN_CONTACT = "Unknown contact"


def _contact_name(contact: Contact | None) -> str:
    if contact is None:
        return UNKNOWN_CONTACT
    name = " ".join(part for part in (contact.first_name, contact.last_name) if part)
    return name or UNKNOWN_CONTACT


def appointment_event_data(appointment: Appointment, contact: Contact | None) -> dict:
    start = (
        appointment.start_time.isoformat()
        if appointment.start_time is not None
        else None
    )
    return {
        "appointment_id": str(appointment.id),
        "title": appointment.title,
        "contact_id": str(appointment.contact_id),
        "contact_name": _contact_name(contact),
        "start_time": start,
        "timezone": appointment.timezone or "UTC",
        "status": appointment.status,
    }


async def record_appointment_change(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    appointment: Appointment,
    event_type: str,
) -> None:
    """Stage the appointment event and, when a calendar is connected, the calendar update."""
    await db.flush()
    contact = await db.get(Contact, appointment.contact_id)
    await stage_event(
        db,
        tenant_id=tenant_id,
        event_type=event_type,
        data=appointment_event_data(appointment, contact),
    )
    if (
        appointment.calendar_event_id is not None
        or await calendar_connection(db, tenant_id) is not None
    ):
        stage_calendar_sync(db, tenant_id=tenant_id, appointment_id=appointment.id)


async def record_appointment_updated(
    db: AsyncSession, *, tenant_id: UUID, appointment: Appointment
) -> None:
    await record_appointment_change(
        db,
        tenant_id=tenant_id,
        appointment=appointment,
        event_type=EVENT_APPOINTMENT_UPDATED,
    )


async def record_appointment_removed(
    db: AsyncSession, *, tenant_id: UUID, appointment: Appointment
) -> None:
    """Queue removal of the appointment's calendar event. The caller deletes the row and commits."""
    if (
        appointment.calendar_event_id is not None
        and appointment.calendar_provider is not None
    ):
        stage_calendar_removal(
            db,
            tenant_id=tenant_id,
            provider=appointment.calendar_provider,
            event_id=appointment.calendar_event_id,
            appointment_id=appointment.id,
        )


async def record_contact_created(
    db: AsyncSession, *, tenant_id: UUID, contact: Contact
) -> None:
    await db.flush()
    await stage_event(
        db,
        tenant_id=tenant_id,
        event_type=EVENT_CONTACT_CREATED,
        data={
            "contact_id": str(contact.id),
            "name": _contact_name(contact),
            "email": contact.email,
        },
    )
