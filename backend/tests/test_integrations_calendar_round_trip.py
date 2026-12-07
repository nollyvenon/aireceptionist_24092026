"""Calendar round trips against the recorded Google and Outlook contracts.

Each test connects through the real consent endpoints, books through the appointments API, runs the
queued calendar jobs, and checks what the provider was asked and what the appointment now records.
"""

import pytest
from fastapi.testclient import TestClient

from tests.integration_contracts import reset_transport, use_contract
from tests.integration_helpers import (
    book,
    calendar_event_of,
    connect_oauth,
    connection_row,
    create_contact,
    drain_jobs,
    expire_access_token,
    headers_for,
    status_of,
    update_appointment,
)
from tests.support import Seed


@pytest.fixture(autouse=True)
def _release_transport():
    yield
    reset_transport()


def test_google_calendar_round_trip_books_moves_cancels_refreshes_and_disconnects(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-google-calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    contract = use_contract("google_calendar")

    location = connect_oauth(client, owner, "google_calendar")
    assert "provider=google_calendar" in location and "result=connected" in location
    connected = status_of(client, owner, "google_calendar")
    assert connected["status"] == "connected"
    assert connected["external_account"] == "calendar.owner@example.test"

    first = book(client, owner, contact_id)
    drain_jobs()
    assert calendar_event_of(first["id"]) == ("google_calendar", "evt_recorded_1")

    update_appointment(
        client,
        owner,
        first["id"],
        start_time="2027-01-12T16:00:00",
        end_time="2027-01-12T17:00:00",
    )
    drain_jobs()

    update_appointment(client, owner, first["id"], status="cancelled")
    drain_jobs()
    assert calendar_event_of(first["id"]) == (None, None)

    expire_access_token(connection_row(owner["tenant_id"], "google_calendar").id)
    follow_up = book(
        client,
        owner,
        contact_id,
        title="Follow-up call",
        start="2027-01-13T14:00:00",
        end="2027-01-13T15:00:00",
    )
    drain_jobs()
    assert calendar_event_of(follow_up["id"]) == ("google_calendar", "evt_recorded_2")

    disconnected = client.delete(
        "/api/v1/integrations/google_calendar", headers=headers_for(owner)
    )
    assert disconnected.status_code == 200, disconnected.text
    assert disconnected.json() == {
        "status": "disconnected",
        "revoked_at_provider": True,
    }
    assert status_of(client, owner, "google_calendar")["status"] == "not_connected"
    contract.assert_complete()


def test_outlook_calendar_round_trip_books_moves_cancels_refreshes_and_disconnects(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-outlook-calendar")
    contact_id = create_contact(client, owner, first_name="Ada", last_name="Lovelace")
    contract = use_contract("outlook_calendar")

    location = connect_oauth(client, owner, "outlook_calendar")
    assert "provider=outlook_calendar" in location and "result=connected" in location
    connected = status_of(client, owner, "outlook_calendar")
    assert connected["status"] == "connected"
    assert connected["external_account"] == "calendar.owner@example.test"

    first = book(client, owner, contact_id)
    drain_jobs()
    assert calendar_event_of(first["id"]) == ("outlook_calendar", "AAMkAGI-recorded-1")

    update_appointment(
        client,
        owner,
        first["id"],
        start_time="2027-01-12T16:00:00",
        end_time="2027-01-12T17:00:00",
    )
    drain_jobs()

    update_appointment(client, owner, first["id"], status="cancelled")
    drain_jobs()
    assert calendar_event_of(first["id"]) == (None, None)

    expire_access_token(connection_row(owner["tenant_id"], "outlook_calendar").id)
    follow_up = book(
        client,
        owner,
        contact_id,
        title="Follow-up call",
        start="2027-01-13T14:00:00",
        end="2027-01-13T15:00:00",
    )
    drain_jobs()
    assert calendar_event_of(follow_up["id"]) == (
        "outlook_calendar",
        "AAMkAGI-recorded-2",
    )

    disconnected = client.delete(
        "/api/v1/integrations/outlook_calendar", headers=headers_for(owner)
    )
    assert disconnected.status_code == 200, disconnected.text
    # Microsoft identity has no revocation endpoint, so only the local tokens are removed.
    assert disconnected.json() == {
        "status": "disconnected",
        "revoked_at_provider": False,
    }
    contract.assert_complete()
