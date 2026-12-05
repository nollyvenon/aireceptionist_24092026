"""Helpers shared by the integration test modules.

The consent flow, bookings, contacts and job runs all go through the real HTTP API and the real job
queue. Only the provider's network is replaced, by a recorded contract (tests/integration_contracts.py).
"""

from __future__ import annotations

from datetime import datetime, timedelta
from typing import Any
from urllib.parse import parse_qs, urlsplit
from uuid import UUID

import httpx
from fastapi.testclient import TestClient

from app.models.models import Appointment, Contact, IntegrationConnection
from app.services.integrations.transport import override_transport
from app.services.jobs import run_due_jobs
from tests.support import Seed, rows, run_db, update_row, utc_now_naive

MAX_DRAIN_ROUNDS = 25
TEST_AUTH_CODE = "recorded-code"
PUBLIC_ADDRESS = "93.184.216.34"
Route = tuple[int, Any]


def serve_routes(
    routes: dict[tuple[str, str], Route], seen: list[httpx.Request] | None = None
) -> None:
    """Answer each (method, URL without query) from `routes`. A request with no route fails the test."""

    def handle(request: httpx.Request) -> httpx.Response:
        key = (request.method, str(request.url.copy_with(query=None)))
        if seen is not None:
            seen.append(request)
        if key not in routes:
            raise AssertionError(f"unexpected provider request {key}")
        status, body = routes[key]
        return (
            httpx.Response(status)
            if body is None
            else httpx.Response(status, json=body)
        )

    override_transport(
        httpx.MockTransport(handle), resolver=lambda host: [PUBLIC_ADDRESS]
    )


def serve_script(script: list[Route], seen: list[httpx.Request] | None = None) -> None:
    """Answer requests in order, one scripted response each. Running past the script fails the test."""
    pending = list(script)

    def handle(request: httpx.Request) -> httpx.Response:
        if seen is not None:
            seen.append(request)
        if not pending:
            raise AssertionError(
                f"provider request beyond the script: {request.method} {request.url}"
            )
        status, body = pending.pop(0)
        return (
            httpx.Response(status)
            if body is None
            else httpx.Response(status, json=body)
        )

    override_transport(
        httpx.MockTransport(handle), resolver=lambda host: [PUBLIC_ADDRESS]
    )


def _refuse_provider_call(request: httpx.Request) -> httpx.Response:
    raise AssertionError(f"unexpected provider request {request.method} {request.url}")


def resolve_publicly() -> None:
    """Resolve every host to a public address, and refuse provider calls until a test serves its routes.

    Endpoint URLs are checked against DNS when they are saved, so tests must not depend on the sandbox's DNS.
    """
    override_transport(
        httpx.MockTransport(_refuse_provider_call),
        resolver=lambda host: [PUBLIC_ADDRESS],
    )


def headers_for(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def drain_jobs(now: datetime | None = None) -> list[tuple[Any, str]]:
    """Run due background jobs until the queue is empty, the way the worker does. Returns every outcome."""
    outcomes: list[tuple[Any, str]] = []
    for _ in range(MAX_DRAIN_ROUNDS):

        async def work(db, moment=now):
            return await run_due_jobs(
                db, worker_id="integration-tests", limit=50, now=moment
            )

        batch = run_db(work)
        if not batch:
            return outcomes
        outcomes.extend(batch)
    recent = [status for _, status in outcomes[-6:]]
    raise AssertionError(
        f"background jobs did not settle after {MAX_DRAIN_ROUNDS} rounds; last outcomes: {recent}"
    )


def connection_row(tenant_id: UUID, provider: str) -> IntegrationConnection | None:
    found = rows(
        IntegrationConnection,
        IntegrationConnection.tenant_id == tenant_id,
        IntegrationConnection.provider == provider,
    )
    return found[0] if found else None


def expire_access_token(connection_id: UUID) -> None:
    """Make the saved access token look expired, so the next call must refresh it."""
    update_row(
        IntegrationConnection,
        connection_id,
        token_expires_at=utc_now_naive() - timedelta(minutes=5),
    )


def connect_oauth(client: TestClient, owner: dict, provider: str) -> str:
    """Run the consent flow through the API: start it, then deliver the provider's redirect. Returns the redirect target."""
    start = client.post(
        f"/api/v1/integrations/{provider}/oauth/start", headers=headers_for(owner)
    )
    assert start.status_code == 200, start.text
    state = parse_qs(urlsplit(start.json()["authorization_url"]).query)["state"][0]
    callback = client.get(
        "/api/v1/integrations/oauth/callback",
        params={"code": TEST_AUTH_CODE, "state": state},
        follow_redirects=False,
    )
    assert callback.status_code == 303, callback.text
    return callback.headers["location"]


def status_of(client: TestClient, owner: dict, provider: str) -> dict:
    listing = client.get("/api/v1/integrations", headers=headers_for(owner))
    assert listing.status_code == 200, listing.text
    return next(
        item for item in listing.json()["items"] if item["provider"] == provider
    )


def create_contact(client: TestClient, owner: dict, **fields: Any) -> str:
    response = client.post("/api/v1/contacts", json=fields, headers=headers_for(owner))
    assert response.status_code == 200, response.text
    return response.json()["id"]


def book(
    client: TestClient,
    owner: dict,
    contact_id: str,
    *,
    title: str = "Initial consultation",
    start: str = "2027-01-12T14:00:00",
    end: str = "2027-01-12T15:00:00",
) -> dict:
    response = client.post(
        "/api/v1/appointments",
        json={
            "contact_id": contact_id,
            "title": title,
            "start_time": start,
            "end_time": end,
        },
        headers=headers_for(owner),
    )
    assert response.status_code == 200, response.text
    return response.json()


def update_appointment(
    client: TestClient, owner: dict, appointment_id: str, **fields: Any
) -> dict:
    response = client.put(
        f"/api/v1/appointments/{appointment_id}",
        json=fields,
        headers=headers_for(owner),
    )
    assert response.status_code == 200, response.text
    return response.json()


def calendar_event_of(appointment_id: str) -> tuple[str | None, str | None]:
    """The provider and event ID the appointment was booked under, as the database holds them now."""
    row = rows(Appointment, Appointment.id == UUID(appointment_id))[0]
    return row.calendar_provider, row.calendar_event_id


def contact_row(contact_id: str) -> Contact:
    return rows(Contact, Contact.id == UUID(contact_id))[0]
