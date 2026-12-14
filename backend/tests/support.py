"""Shared helpers for the test suite.

These live in a regular module rather than conftest.py, because test modules
cannot import conftest.py by name. Import this module only after the
environment variables set in tests/conftest.py are in place, because
app.config reads its settings when app.models is imported.
"""

from __future__ import annotations

import asyncio
import os
from datetime import datetime, timedelta, timezone
from uuid import UUID, uuid4

from fastapi.testclient import TestClient
from sqlalchemy import create_engine, select
from sqlalchemy.ext.asyncio import AsyncSession, create_async_engine
from sqlalchemy.orm import Session
from sqlalchemy.pool import NullPool

from app.models.models import (
    AIAgent,
    Appointment,
    Call,
    Company,
    Contact,
    KnowledgeBaseDoc,
    PhoneNumber,
    Subscription,
    Tenant,
    User,
)
from app.security.security import hash_password

TEST_PASSWORD = "TestPassword123"
TEST_DATABASE_URL = os.environ["TEST_DATABASE_URL"]
# Requests are sent to a host the TrustedHost middleware accepts. The TestClient
# default ("testserver") is not on the allow list, so the real middleware rejects it.
TEST_BASE_URL = "http://voicedesk.ai"

sync_engine = create_engine(TEST_DATABASE_URL, future=True)
ASYNC_TEST_URL = TEST_DATABASE_URL.replace("postgresql://", "postgresql+asyncpg://", 1)


def run_db(work):
    """Run work(session) against the test database on its own event loop, and return its result."""

    async def runner():
        engine = create_async_engine(ASYNC_TEST_URL, poolclass=NullPool)
        try:
            async with AsyncSession(engine, expire_on_commit=False) as session:
                return await work(session)
        finally:
            await engine.dispose()

    return asyncio.run(runner())


def utc_now_naive() -> datetime:
    """Current UTC time in the naive form the models store."""
    return datetime.now(timezone.utc).replace(tzinfo=None)


class Seed:
    """Creates fixtures through the public API where possible, and through the
    database only for rows the API cannot create yet (other tenants' records,
    team members of other roles, company and agent rows)."""

    def __init__(self, client: TestClient) -> None:
        self.client = client

    @staticmethod
    def _session() -> Session:
        return Session(sync_engine)

    def owner(self, slug: str) -> dict:
        """Register a new tenant through the real registration endpoint."""
        email = f"owner@{slug}.example.com"
        response = self.client.post(
            "/api/v1/auth/register",
            json={
                "email": email,
                "password": TEST_PASSWORD,
                "first_name": "Olive",
                "last_name": "Owner",
                "tenant_name": f"{slug} Ltd",
                "tenant_slug": slug,
            },
        )
        assert response.status_code == 200, response.text
        tokens = response.json()
        with self._session() as session:
            user = session.execute(select(User).where(User.email == email)).scalar_one()
            tenant_id = user.tenant_id
            user_id = user.id
        return {
            "tenant_id": tenant_id,
            "user_id": user_id,
            "email": email,
            "access_token": tokens["access_token"],
            "refresh_token": tokens["refresh_token"],
        }

    def member(self, tenant_id: UUID, role: str, slug: str) -> str:
        """Add an active user with the given role to a tenant. Returns the email."""
        email = f"{role}.{uuid4().hex[:8]}@{slug}.example.com"
        with self._session() as session:
            session.add(
                User(
                    tenant_id=tenant_id,
                    email=email,
                    password_hash=hash_password(TEST_PASSWORD),
                    first_name=role,
                    last_name="Member",
                    role=role,
                    is_active=True,
                    email_verified=True,
                )
            )
            session.commit()
        return email

    def login(self, email: str) -> str:
        """Log in through the real login endpoint and return the access token."""
        response = self.client.post(
            "/api/v1/auth/login",
            json={"email": email, "password": TEST_PASSWORD},
        )
        assert response.status_code == 200, response.text
        return response.json()["access_token"]

    def tenant(self, slug: str) -> UUID:
        """Create a tenant row directly, for cross-tenant scenarios."""
        with self._session() as session:
            tenant = Tenant(
                name=f"{slug} Inc",
                slug=slug,
                email=f"{slug}@example.com",
                type="small_business",
                plan="starter",
            )
            session.add(tenant)
            session.commit()
            return tenant.id

    def company(self, tenant_id: UUID, name: str = "Globex") -> UUID:
        with self._session() as session:
            company = Company(tenant_id=tenant_id, name=name)
            session.add(company)
            session.commit()
            return company.id

    def contact(self, tenant_id: UUID, first_name: str = "Ada", phone: str | None = None) -> UUID:
        with self._session() as session:
            contact = Contact(tenant_id=tenant_id, first_name=first_name, phone=phone)
            session.add(contact)
            session.commit()
            return contact.id

    def agent(self, tenant_id: UUID, name: str = "Front Desk") -> UUID:
        with self._session() as session:
            agent = AIAgent(tenant_id=tenant_id, name=name)
            session.add(agent)
            session.commit()
            return agent.id

    def call(
        self,
        tenant_id: UUID,
        status: str = "completed",
        started_at: datetime | None = None,
        *,
        call_sid: str | None = None,
        direction: str = "inbound",
        phone_number_id: UUID | None = None,
        contact_id: UUID | None = None,
        recording_url: str | None = None,
        call_metadata: dict | None = None,
    ) -> UUID:
        with self._session() as session:
            call = Call(
                tenant_id=tenant_id,
                from_number="+15550001",
                to_number="+15550002",
                direction=direction,
                status=status,
                started_at=started_at or utc_now_naive(),
                call_sid=call_sid,
                phone_number_id=phone_number_id,
                contact_id=contact_id,
                recording_url=recording_url,
                call_metadata=call_metadata or {},
            )
            session.add(call)
            session.commit()
            return call.id

    def appointment(self, tenant_id: UUID, contact_id: UUID, title: str = "Consultation") -> UUID:
        start = utc_now_naive() + timedelta(days=1)
        with self._session() as session:
            appointment = Appointment(
                tenant_id=tenant_id,
                contact_id=contact_id,
                title=title,
                start_time=start,
                end_time=start + timedelta(hours=1),
            )
            session.add(appointment)
            session.commit()
            return appointment.id

    def subscription(self, tenant_id: UUID, plan: str = "professional", status: str = "active") -> UUID:
        with self._session() as session:
            subscription = Subscription(tenant_id=tenant_id, plan=plan, status=status)
            session.add(subscription)
            session.commit()
            return subscription.id

    def phone_number(
        self,
        tenant_id: UUID,
        number: str = "+15550100",
        ai_agent_id: UUID | None = None,
        *,
        recording_enabled: bool = True,
    ) -> UUID:
        with self._session() as session:
            phone_number = PhoneNumber(
                tenant_id=tenant_id,
                number=number,
                ai_agent_id=ai_agent_id,
                recording_enabled=recording_enabled,
            )
            session.add(phone_number)
            session.commit()
            return phone_number.id

    def document(self, tenant_id: UUID, title: str = "Opening hours", content: str | None = None) -> UUID:
        with self._session() as session:
            document = KnowledgeBaseDoc(
                tenant_id=tenant_id, title=title, document_type="faq", content=content
            )
            session.add(document)
            session.commit()
            return document.id

    def set_tenant_active(self, tenant_id: UUID, active: bool) -> None:
        with self._session() as session:
            session.get(Tenant, tenant_id).is_active = active
            session.commit()

    def set_user_active_by_email(self, email: str, active: bool) -> None:
        with self._session() as session:
            user = session.execute(select(User).where(User.email == email)).scalar_one()
            user.is_active = active
            session.commit()

    @staticmethod
    def headers(token: str) -> dict:
        return {"Authorization": f"Bearer {token}"}


def connect_provider(client: TestClient, owner: dict, provider: str, credentials: dict) -> None:
    """Save a workspace's provider credentials through the real providers endpoint."""
    response = client.put(
        f"/api/v1/providers/{provider}",
        json={"credentials": credentials},
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 200, response.text


def connect_twilio(client: TestClient, owner: dict, auth_token: str = "f" * 32) -> None:
    connect_provider(
        client,
        owner,
        "twilio",
        {"account_sid": "AC" + "e" * 32, "auth_token": auth_token},
    )


def save_receptionist(client: TestClient, owner: dict, **overrides) -> dict:
    """Change some receptionist settings and keep the rest, through the real settings endpoint."""
    headers = Seed.headers(owner["access_token"])
    current = client.get("/api/v1/receptionist/settings", headers=headers).json()
    response = client.put(
        "/api/v1/receptionist/settings", json={**current, **overrides}, headers=headers
    )
    assert response.status_code == 200, response.text
    return response.json()


def rows(model, *conditions) -> list:
    """Read rows through a separate synchronous session, to check what a request wrote."""
    query = select(model)
    if conditions:
        query = query.where(*conditions)
    with Session(sync_engine) as session:
        return list(session.execute(query).scalars().all())


def update_row(model, row_id, **values) -> None:
    """Change stored values directly, to set up states the API cannot reach."""
    with Session(sync_engine) as session:
        row = session.get(model, row_id)
        for key, value in values.items():
            setattr(row, key, value)
        session.commit()


class FakeTwilio:
    """Stands in for the workspace's Twilio client. Records what it was asked and can be told to fail."""

    def __init__(
        self,
        *,
        create_error: Exception | None = None,
        transfer_error: Exception | None = None,
        delete_error: Exception | None = None,
        recording_error: Exception | None = None,
    ) -> None:
        self.create_error = create_error
        self.transfer_error = transfer_error
        self.delete_error = delete_error
        self.recording_error = recording_error
        self.created: list[dict] = []
        self.transfers: list[tuple[str, str]] = []
        self.recordings_started: list[tuple[str, str]] = []
        self.recordings_deleted: list[str] = []
        self.recordings_stopped: list[tuple[str, str]] = []

    def create_call(self, from_number, to_number, twiml_url, status_callback=None) -> str:
        if self.create_error is not None:
            raise self.create_error
        self.created.append(
            {
                "from_number": from_number,
                "to_number": to_number,
                "twiml_url": twiml_url,
                "status_callback": status_callback,
            }
        )
        return "CA" + "9" * 32

    def transfer_call(self, call_sid: str, to_number: str) -> None:
        if self.transfer_error is not None:
            raise self.transfer_error
        self.transfers.append((call_sid, to_number))

    def start_recording(self, call_sid: str, status_callback_url: str) -> str:
        if self.recording_error is not None:
            raise self.recording_error
        self.recordings_started.append((call_sid, status_callback_url))
        return "RE" + "8" * 32

    def stop_recording(self, call_sid: str, recording_sid: str) -> None:
        if self.recording_error is not None:
            raise self.recording_error
        self.recordings_stopped.append((call_sid, recording_sid))

    def delete_recording(self, recording_sid: str) -> None:
        if self.delete_error is not None:
            raise self.delete_error
        self.recordings_deleted.append(recording_sid)

    def install(self, monkeypatch, module) -> None:
        """Make the module's Twilio builder return this fake for every workspace."""

        async def build(db, tenant_id):
            return self

        monkeypatch.setattr(module, "build_twilio_service", build)
