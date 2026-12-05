"""Booking appointments as events on Google Calendar or Outlook Calendar.

Appointment times are stored as naive wall-clock times in the appointment's own timezone. They are
converted to UTC instants here, so both providers receive unambiguous times and the result does not
depend on how each provider names time zones. No attendees are added: an invitation email to a
contact would need the consent check that phase 4 applies to messages.
"""

from dataclasses import dataclass
from datetime import datetime, timedelta, timezone
from urllib.parse import quote
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from app.services.integrations.catalog import get_integration
from app.services.integrations.transport import (
    IntegrationError,
    RemoteNotFoundError,
    send,
)

GOOGLE_EVENTS_URL = "https://www.googleapis.com/calendar/v3/calendars/primary/events"
GRAPH_EVENTS_URL = "https://graph.microsoft.com/v1.0/me/events"
DEFAULT_DURATION = timedelta(hours=1)
JSON_HEADERS = {"Accept": "application/json"}


@dataclass(frozen=True)
class BookingEvent:
    appointment_id: str
    title: str
    description: str | None
    start_local: datetime
    end_local: datetime | None
    timezone_name: str


def to_utc(wall_clock: datetime, zone_name: str) -> datetime:
    """Interpret a naive wall-clock time in a zone and return the naive UTC instant.

    An unknown zone name falls back to UTC. The booking then uses the wall-clock time as UTC, which is
    the same behaviour appointments already have when no zone is set.
    """
    try:
        zone = ZoneInfo(zone_name)
    except (ZoneInfoNotFoundError, ValueError):
        zone = timezone.utc
    local = wall_clock.replace(tzinfo=zone)
    return local.astimezone(timezone.utc).replace(tzinfo=None)


def _window(event: BookingEvent) -> tuple[datetime, datetime]:
    start = to_utc(event.start_local, event.timezone_name)
    end_local = event.end_local or (event.start_local + DEFAULT_DURATION)
    end = to_utc(end_local, event.timezone_name)
    if end <= start:
        end = start + DEFAULT_DURATION
    return start, end


def _google_body(event: BookingEvent) -> dict:
    start, end = _window(event)
    return {
        "summary": event.title,
        "description": event.description or "",
        "start": {"dateTime": start.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:%SZ")},
        "extendedProperties": {
            "private": {"voicedeskAppointmentId": event.appointment_id}
        },
    }


def _graph_body(event: BookingEvent) -> dict:
    start, end = _window(event)
    return {
        "subject": event.title,
        "body": {"contentType": "text", "content": event.description or ""},
        "start": {"dateTime": start.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
        "end": {"dateTime": end.strftime("%Y-%m-%dT%H:%M:%S"), "timeZone": "UTC"},
    }


def _bearer(access_token: str) -> dict[str, str]:
    return {**JSON_HEADERS, "Authorization": f"Bearer {access_token}"}


async def create_event(provider: str, access_token: str, event: BookingEvent) -> str:
    """Create the event and return the provider's event ID."""
    if provider == "google_calendar":
        response = await send(
            "POST",
            GOOGLE_EVENTS_URL,
            expected=(200,),
            headers=_bearer(access_token),
            json_body=_google_body(event),
        )
    else:
        response = await send(
            "POST",
            GRAPH_EVENTS_URL,
            expected=(201,),
            headers=_bearer(access_token),
            json_body=_graph_body(event),
        )
    remote_id = response.json().get("id")
    if not isinstance(remote_id, str) or not remote_id:
        raise IntegrationError(
            f"{get_integration(provider).label} did not return an event ID.",
            retryable=False,
        )
    return remote_id


async def update_event(
    provider: str, access_token: str, remote_id: str, event: BookingEvent
) -> None:
    """Replace the event's time, title and description. Raises RemoteNotFoundError if it was deleted."""
    encoded = quote(remote_id, safe="")
    if provider == "google_calendar":
        await send(
            "PATCH",
            f"{GOOGLE_EVENTS_URL}/{encoded}",
            expected=(200,),
            headers=_bearer(access_token),
            json_body=_google_body(event),
        )
    else:
        await send(
            "PATCH",
            f"{GRAPH_EVENTS_URL}/{encoded}",
            expected=(200,),
            headers=_bearer(access_token),
            json_body=_graph_body(event),
        )


async def delete_event(provider: str, access_token: str, remote_id: str) -> None:
    """Remove the event. An event that is already gone counts as removed."""
    encoded = quote(remote_id, safe="")
    base = GOOGLE_EVENTS_URL if provider == "google_calendar" else GRAPH_EVENTS_URL
    try:
        await send(
            "DELETE",
            f"{base}/{encoded}",
            expected=(200, 204),
            headers=_bearer(access_token),
        )
    except RemoteNotFoundError:
        return
    except IntegrationError as exc:
        if exc.status_code == 410:
            return
        raise
