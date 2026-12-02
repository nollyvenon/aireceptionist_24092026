from datetime import datetime, timedelta, timezone
from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def _book(client: TestClient, token: str, contact_id, title: str, days_ahead: int) -> dict:
    start = datetime.now(timezone.utc).replace(tzinfo=None, microsecond=0) + timedelta(days=days_ahead)
    response = client.post(
        "/api/v1/appointments",
        json={
            "contact_id": str(contact_id),
            "title": title,
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(hours=1)).isoformat(),
        },
        headers=Seed.headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def test_book_appointment_for_a_contact_in_the_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-create")
    contact_id = seed.contact(owner["tenant_id"])

    appointment = _book(client, owner["access_token"], contact_id, "Site visit", days_ahead=2)

    assert appointment["contact_id"] == str(contact_id)
    assert appointment["title"] == "Site visit"
    assert appointment["status"] == "scheduled"
    assert appointment["timezone"] == "UTC"


def test_list_orders_by_start_time_and_filters_by_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-list")
    token = owner["access_token"]
    headers = Seed.headers(token)
    contact_id = seed.contact(owner["tenant_id"])
    _book(client, token, contact_id, "Later", days_ahead=3)
    sooner = _book(client, token, contact_id, "Sooner", days_ahead=1)
    client.put(f"/api/v1/appointments/{sooner['id']}", json={"status": "completed"}, headers=headers)

    listing = client.get("/api/v1/appointments", headers=headers).json()
    completed = client.get("/api/v1/appointments", params={"status": "completed"}, headers=headers).json()

    assert listing["total"] == 2
    assert [item["title"] for item in listing["items"]] == ["Sooner", "Later"]
    assert [item["title"] for item in completed["items"]] == ["Sooner"]


def test_filtered_total_counts_only_the_appointments_that_match(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("acme-apt-total")
    token = owner["access_token"]
    headers = Seed.headers(token)
    contact_id = seed.contact(owner["tenant_id"])
    sooner = _book(client, token, contact_id, "Sooner", days_ahead=1)
    _book(client, token, contact_id, "Later", days_ahead=3)
    client.put(f"/api/v1/appointments/{sooner['id']}", json={"status": "completed"}, headers=headers)

    body = client.get("/api/v1/appointments", params={"status": "completed"}, headers=headers).json()

    assert body["total"] == 1
    assert len(body["items"]) == 1


def test_get_update_and_delete_an_appointment(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-crud")
    token = owner["access_token"]
    headers = Seed.headers(token)
    contact_id = seed.contact(owner["tenant_id"])
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)

    fetched = client.get(f"/api/v1/appointments/{appointment_id}", headers=headers)
    updated = client.put(
        f"/api/v1/appointments/{appointment_id}",
        json={"title": "Rescheduled", "description": "Bring the contract"},
        headers=headers,
    )
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-apt-crud"))
    deleted = client.delete(f"/api/v1/appointments/{appointment_id}", headers=Seed.headers(manager))
    gone = client.get(f"/api/v1/appointments/{appointment_id}", headers=headers)

    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Consultation"
    assert updated.status_code == 200
    assert updated.json()["title"] == "Rescheduled"
    assert deleted.json() == {"status": "deleted"}
    assert gone.status_code == 404


def test_unknown_appointment_returns_404_for_every_operation(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-404")
    headers = Seed.headers(owner["access_token"])
    missing = f"/api/v1/appointments/{uuid4()}"

    responses = [
        client.get(missing, headers=headers),
        client.put(missing, json={"title": "x"}, headers=headers),
        client.delete(missing, headers=headers),
    ]

    assert [response.status_code for response in responses] == [404, 404, 404]
    assert all(response.json() == {"detail": "Appointment not found"} for response in responses)


def test_viewer_cannot_book_appointments(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-viewer")
    contact_id = seed.contact(owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-apt-viewer"))

    start = datetime.now(timezone.utc).replace(tzinfo=None) + timedelta(days=1)
    response = client.post(
        "/api/v1/appointments",
        json={
            "contact_id": str(contact_id),
            "title": "Blocked",
            "start_time": start.isoformat(),
            "end_time": (start + timedelta(hours=1)).isoformat(),
        },
        headers=Seed.headers(viewer),
    )

    assert response.status_code == 403


def test_receptionist_cannot_delete_appointments(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-apt-delete-role")
    contact_id = seed.contact(owner["tenant_id"])
    appointment_id = seed.appointment(owner["tenant_id"], contact_id)
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-apt-delete-role"))

    response = client.delete(f"/api/v1/appointments/{appointment_id}", headers=Seed.headers(receptionist))

    assert response.status_code == 403
