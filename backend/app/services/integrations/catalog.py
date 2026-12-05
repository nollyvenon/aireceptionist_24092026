"""The third-party integrations a workspace can connect, and the events they can receive.

A provider connects one of two ways: by OAuth (the workspace authorizes its own account) or by
an incoming webhook URL (Slack and Microsoft Teams). Every event type is listed here once, so
the API, the web and mobile screens, and the outbound webhooks all agree on the names.
"""

from dataclasses import dataclass


class UnknownIntegrationError(LookupError):
    """No integration with this key exists in the catalog."""


KIND_CALENDAR = "calendar"
KIND_NOTIFICATION = "notification"
KIND_CRM = "crm"

AUTH_OAUTH = "oauth"
AUTH_WEBHOOK_URL = "webhook_url"


@dataclass(frozen=True)
class IntegrationInfo:
    key: str
    label: str
    description: str
    kind: str
    auth: str


INTEGRATIONS: dict[str, IntegrationInfo] = {
    "google_calendar": IntegrationInfo(
        key="google_calendar",
        label="Google Calendar",
        description="Books each appointment as an event on the connected Google calendar.",
        kind=KIND_CALENDAR,
        auth=AUTH_OAUTH,
    ),
    "outlook_calendar": IntegrationInfo(
        key="outlook_calendar",
        label="Outlook Calendar",
        description="Books each appointment as an event on the connected Microsoft 365 calendar.",
        kind=KIND_CALENDAR,
        auth=AUTH_OAUTH,
    ),
    "slack": IntegrationInfo(
        key="slack",
        label="Slack",
        description="Posts the events you choose to a Slack channel through an incoming webhook.",
        kind=KIND_NOTIFICATION,
        auth=AUTH_WEBHOOK_URL,
    ),
    "teams": IntegrationInfo(
        key="teams",
        label="Microsoft Teams",
        description="Posts the events you choose to a Teams channel through a Workflows webhook.",
        kind=KIND_NOTIFICATION,
        auth=AUTH_WEBHOOK_URL,
    ),
    "salesforce": IntegrationInfo(
        key="salesforce",
        label="Salesforce",
        description="Keeps contacts in step with Salesforce Contacts, matched by email address.",
        kind=KIND_CRM,
        auth=AUTH_OAUTH,
    ),
    "hubspot": IntegrationInfo(
        key="hubspot",
        label="HubSpot",
        description="Keeps contacts in step with HubSpot contacts, matched by email address.",
        kind=KIND_CRM,
        auth=AUTH_OAUTH,
    ),
}

CALENDAR_PROVIDERS = ("google_calendar", "outlook_calendar")
NOTIFICATION_PROVIDERS = ("slack", "teams")
CRM_PROVIDERS = ("salesforce", "hubspot")

# Events a workspace can subscribe to, by webhook endpoint or by notification channel.
EVENT_APPOINTMENT_REQUESTED = "appointment.requested"
EVENT_APPOINTMENT_CREATED = "appointment.created"
EVENT_APPOINTMENT_UPDATED = "appointment.updated"
EVENT_CONTACT_CREATED = "contact.created"
SUBSCRIBABLE_EVENTS = (
    EVENT_APPOINTMENT_REQUESTED,
    EVENT_APPOINTMENT_CREATED,
    EVENT_APPOINTMENT_UPDATED,
    EVENT_CONTACT_CREATED,
)
# A test ping. It is delivered only when someone asks for one, never by subscription.
TEST_EVENT = "integrations.test"
DEFAULT_NOTIFICATION_EVENTS = (EVENT_APPOINTMENT_REQUESTED, EVENT_APPOINTMENT_CREATED)

# Destination kinds recorded on each delivery.
DESTINATION_WEBHOOK = "webhook"


def get_integration(key: str) -> IntegrationInfo:
    try:
        return INTEGRATIONS[key]
    except KeyError as exc:
        raise UnknownIntegrationError(key) from exc
