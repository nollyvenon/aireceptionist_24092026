"""Catalog of marketplace integrations and the fields each one accepts."""

from typing import Dict, List, Optional, TypedDict


class CatalogEntry(TypedDict):
    name: str
    label: str
    category: str
    status: str
    required_fields: List[str]
    optional_fields: List[str]
    secret_fields: List[str]
    connection_test: bool


_SECRET_FIELDS = ["api_key", "secret", "token", "password", "client_secret", "webhook_secret"]


def _entry(
    name: str,
    label: str,
    category: str,
    required: List[str],
    optional: List[str],
    connection_test: bool = False,
) -> CatalogEntry:
    secrets = [f for f in required + optional if f in _SECRET_FIELDS]
    return CatalogEntry(
        name=name,
        label=label,
        category=category,
        status="available",
        required_fields=required,
        optional_fields=optional,
        secret_fields=secrets,
        connection_test=connection_test,
    )


CATALOG: Dict[str, CatalogEntry] = {
    e["name"]: e
    for e in [
        _entry("stripe", "Stripe", "payments", ["api_key"], ["webhook_secret"], connection_test=True),
        _entry("zapier", "Zapier", "automation", ["api_key"], []),
        _entry("make", "Make", "automation", ["api_key"], []),
        _entry("slack", "Slack", "communication", ["token"], ["channel"]),
        _entry("google_calendar", "Google Calendar", "calendar", ["client_secret"], ["calendar_id"]),
        _entry("microsoft_teams", "Microsoft Teams", "communication", ["token"], ["team_id"]),
        _entry("zoom", "Zoom", "meetings", ["client_secret"], ["account_id"]),
        _entry("google_meet", "Google Meet", "meetings", ["client_secret"], []),
        _entry("mailchimp", "Mailchimp", "marketing", ["api_key"], ["list_id"]),
        _entry("hubspot", "HubSpot", "crm", ["token"], []),
        _entry("salesforce", "Salesforce", "crm", ["client_secret"], ["instance_url"]),
    ]
}


def get_entry(name: str) -> Optional[CatalogEntry]:
    return CATALOG.get(name)
