"""Request and response shapes for the integrations API. Secret values are never part of any response."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field, field_validator

from app.services.integrations.catalog import SUBSCRIBABLE_EVENTS

MAX_EVENTS_PER_SUBSCRIPTION = len(SUBSCRIBABLE_EVENTS)


def _check_events(events: list[str]) -> list[str]:
    unknown = sorted(set(events) - set(SUBSCRIBABLE_EVENTS))
    if unknown:
        raise ValueError(f"Unknown event type(s): {', '.join(unknown)}.")
    # Keep the order the catalog defines, without duplicates.
    return [event for event in SUBSCRIBABLE_EVENTS if event in events]


class IntegrationStatusOut(BaseModel):
    provider: str
    label: str
    description: str
    kind: Literal["calendar", "notification", "crm"]
    auth: Literal["oauth", "webhook_url"]
    # False when the platform operator has not registered the OAuth app for this provider.
    available: bool
    status: Literal["not_connected", "connected", "needs_reauth"]
    external_account: str | None = None
    connected_at: datetime | None = None
    last_synced_at: datetime | None = None
    last_error: str | None = None
    events: list[str] = Field(default_factory=list)
    linked_records: int | None = None


class IntegrationListOut(BaseModel):
    items: list[IntegrationStatusOut]


class OAuthStartOut(BaseModel):
    authorization_url: str


class WebhookUrlIn(BaseModel):
    webhook_url: str = Field(min_length=1, max_length=2048)


class NotificationSettingsIn(BaseModel):
    events: list[str] = Field(min_length=1, max_length=MAX_EVENTS_PER_SUBSCRIPTION)

    @field_validator("events")
    @classmethod
    def _known_events(cls, value: list[str]) -> list[str]:
        return _check_events(value)


class DisconnectOut(BaseModel):
    status: Literal["disconnected"]
    # False when the provider has no revocation endpoint (Microsoft) or the provider could not be reached.
    revoked_at_provider: bool


class ProviderActionOut(BaseModel):
    status: Literal["connected", "needs_reauth", "queued", "failed"]
    message: str
    delivery_id: UUID | None = None


class OutboundWebhookCreate(BaseModel):
    name: str = Field(min_length=1, max_length=120)
    url: str = Field(min_length=1, max_length=2048)
    events: list[str] = Field(min_length=1, max_length=MAX_EVENTS_PER_SUBSCRIPTION)

    @field_validator("name")
    @classmethod
    def _trim_name(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("Enter a name for the endpoint.")
        return cleaned

    @field_validator("events")
    @classmethod
    def _known_events(cls, value: list[str]) -> list[str]:
        return _check_events(value)


class OutboundWebhookUpdate(BaseModel):
    name: str | None = Field(default=None, min_length=1, max_length=120)
    url: str | None = Field(default=None, min_length=1, max_length=2048)
    events: list[str] | None = Field(
        default=None, min_length=1, max_length=MAX_EVENTS_PER_SUBSCRIPTION
    )
    is_active: bool | None = None

    @field_validator("events")
    @classmethod
    def _known_events(cls, value: list[str] | None) -> list[str] | None:
        return _check_events(value) if value is not None else None


class OutboundWebhookOut(BaseModel):
    id: UUID
    name: str
    url_host: str
    events: list[str]
    is_active: bool
    created_at: datetime
    updated_at: datetime


class OutboundWebhookCreatedOut(OutboundWebhookOut):
    # Shown once, when the endpoint is created or its secret is rotated. It is stored sealed and never returned again.
    signing_secret: str


class OutboundWebhookSecretOut(BaseModel):
    id: UUID
    signing_secret: str


class OutboundWebhookListOut(BaseModel):
    items: list[OutboundWebhookOut]


class DeliveryOut(BaseModel):
    id: UUID
    event_id: UUID
    event_type: str
    status: Literal["pending", "retrying", "delivered", "dead"]
    attempts: int
    response_status: int | None = None
    last_error: str | None = None
    created_at: datetime
    delivered_at: datetime | None = None


class DeliveryListOut(BaseModel):
    items: list[DeliveryOut]


class EventTypesOut(BaseModel):
    items: list[str]
