"""Helpers for the platform console tests: platform admin fixtures and direct writes that the API cannot make."""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime
from uuid import UUID

from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.models.models import (
    Conversation,
    Message,
    RoleEnum,
    Tenant,
    User,
)
from app.security.security import create_access_token, session_claims
from tests.support import Seed, rows, sync_engine, update_row

OPERATOR_SLUG = "voicedesk-ops"


@dataclass(frozen=True)
class PlatformAdmin:
    user_id: UUID
    tenant_id: UUID
    email: str
    token: str

    @property
    def headers(self) -> dict:
        return Seed.headers(self.token)


def make_platform_admin(seed: Seed, *, slug: str = OPERATOR_SLUG, two_factor: bool = True) -> PlatformAdmin:
    """A super_admin in the operator workspace. The token is minted directly, so the admin's 2FA state is the only variable."""
    owner = seed.owner(slug)
    email = seed.member(owner["tenant_id"], RoleEnum.SUPER_ADMIN, slug)
    user = rows(User, User.email == email)[0]
    update_row(User, user.id, two_factor_enabled=two_factor)
    token = create_access_token(data=session_claims(user))
    return PlatformAdmin(user_id=user.id, tenant_id=owner["tenant_id"], email=email, token=token)


def plan_body(code: str, **overrides) -> dict:
    """A valid plan payload. Tests override only the fields they exercise."""
    return {
        "code": code,
        "name": code.title(),
        "monthly_price_cents": 4900,
        "currency": "USD",
        "calls_per_month": 500,
        "sms_per_month": 200,
        "max_seats": 3,
        "sort_order": 1,
        **overrides,
    }


def tenant_id_for(slug: str) -> UUID:
    return rows(Tenant, Tenant.slug == slug)[0].id


def add_outbound_sms(tenant_id: UUID, contact_id: UUID, count: int, created_at: datetime | None = None) -> None:
    """Outbound SMS rows in one conversation, for the usage view."""
    with Session(sync_engine) as session:
        conversation = Conversation(tenant_id=tenant_id, contact_id=contact_id, channel="sms")
        session.add(conversation)
        session.flush()
        for index in range(count):
            fields = {"created_at": created_at} if created_at is not None else {}
            session.add(
                Message(
                    tenant_id=tenant_id,
                    conversation_id=conversation.id,
                    direction="outbound",
                    channel="sms",
                    status="sent",
                    body=f"Reminder {index}",
                    **fields,
                )
            )
        session.commit()


def admin_get(client: TestClient, admin: PlatformAdmin, path: str, **kwargs):
    return client.get(f"/api/v1/platform{path}", headers=admin.headers, **kwargs)


def admin_post(client: TestClient, admin: PlatformAdmin, path: str, json: dict | None = None):
    return client.post(f"/api/v1/platform{path}", headers=admin.headers, json=json)


def admin_put(client: TestClient, admin: PlatformAdmin, path: str, json: dict | None = None):
    return client.put(f"/api/v1/platform{path}", headers=admin.headers, json=json)


def admin_patch(client: TestClient, admin: PlatformAdmin, path: str, json: dict | None = None):
    return client.patch(f"/api/v1/platform{path}", headers=admin.headers, json=json)


def admin_delete(client: TestClient, admin: PlatformAdmin, path: str):
    return client.delete(f"/api/v1/platform{path}", headers=admin.headers)
