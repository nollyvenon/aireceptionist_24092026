"""Slack and Microsoft Teams notifications through incoming webhook URLs.

A notification is one short summary line, built from the event. Slack takes a `text` body. Teams
takes a Workflows message with an Adaptive Card. The webhook URL is the credential, so it is
validated against the host each provider issues it from and is stored sealed.
"""

from urllib.parse import urlsplit

from app.services.integrations.catalog import (
    EVENT_APPOINTMENT_CREATED,
    EVENT_APPOINTMENT_REQUESTED,
    EVENT_APPOINTMENT_UPDATED,
    EVENT_CONTACT_CREATED,
    TEST_EVENT,
)
from app.services.integrations.transport import send
from app.services.integrations.webhooks import EndpointUrlError, validate_endpoint_url

MAX_SUMMARY_CHARACTERS = 300
SLACK_HOST = "hooks.slack.com"
SLACK_PATH_PREFIX = "/services/"
TEAMS_HOST_SUFFIXES = (".webhook.office.com", ".logic.azure.com")


class NotificationUrlError(ValueError):
    """The webhook URL does not belong to the provider it was entered for."""


def validate_notification_url(provider: str, url: str) -> str:
    """Return the normalized URL, or raise NotificationUrlError with a message the user can act on."""
    try:
        normalized, host = validate_endpoint_url(url)
    except EndpointUrlError as exc:
        raise NotificationUrlError(str(exc)) from exc
    if provider == "slack":
        if host != SLACK_HOST or not urlsplit(normalized).path.startswith(
            SLACK_PATH_PREFIX
        ):
            raise NotificationUrlError(
                "Slack webhook URLs start with https://hooks.slack.com/services/."
            )
    elif not host.endswith(TEAMS_HOST_SUFFIXES):
        raise NotificationUrlError(
            "Teams webhook URLs come from Power Automate Workflows, on webhook.office.com or logic.azure.com."
        )
    return normalized


def _text(value: object) -> str:
    return str(value or "").strip()


def summarize(envelope: dict) -> str:
    """One line describing the event, using only the fields the event carries."""
    event_type = envelope["type"]
    data = envelope.get("data") or {}
    if event_type == EVENT_APPOINTMENT_REQUESTED:
        text = f"New appointment request: {_text(data.get('title'))} from {_text(data.get('contact_name'))}"
    elif event_type == EVENT_APPOINTMENT_CREATED:
        text = f"Appointment booked: {_text(data.get('title'))} for {_text(data.get('contact_name'))} at {_text(data.get('start_time')) or 'no time set'}"
    elif event_type == EVENT_APPOINTMENT_UPDATED:
        text = f"Appointment updated: {_text(data.get('title'))} for {_text(data.get('contact_name'))} ({_text(data.get('status'))})"
    elif event_type == EVENT_CONTACT_CREATED:
        text = f"New contact: {_text(data.get('name'))}"
    elif event_type == TEST_EVENT:
        text = "VoiceDesk AI test message: this channel is connected."
    else:
        text = f"VoiceDesk AI event: {event_type}"
    return text[:MAX_SUMMARY_CHARACTERS]


def payload_for(provider: str, envelope: dict) -> dict:
    summary = summarize(envelope)
    if provider == "slack":
        return {"text": summary}
    return {
        "type": "message",
        "attachments": [
            {
                "contentType": "application/vnd.microsoft.card.adaptive",
                "contentUrl": None,
                "content": {
                    "$schema": "http://adaptivecards.io/schemas/adaptive-card.json",
                    "type": "AdaptiveCard",
                    "version": "1.4",
                    "body": [
                        {
                            "type": "TextBlock",
                            "text": summary,
                            "wrap": True,
                            "weight": "Bolder",
                        }
                    ],
                },
            }
        ],
    }


async def post_notification(provider: str, webhook_url: str, envelope: dict) -> int:
    """Post the event to the channel and return the HTTP status. A refusal raises IntegrationError."""
    response = await send(
        "POST",
        webhook_url,
        expected=(200, 201, 202, 204),
        json_body=payload_for(provider, envelope),
    )
    return response.status_code
