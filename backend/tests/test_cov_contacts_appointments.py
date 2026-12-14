"""Contacts and appointments API: search and filters, reference checks, updates, deletion and not-found rules."""

from datetime import timedelta
from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Appointment, Contact, RoleEnum
from app.services.clock import utc_now
from tests.support import Seed, rows, update_row


def _create_contact(client: TestClient, headers: dict, **body) -> dict:
    payload = {"first_name": "Ada", **body}
    response = client.post("/api/v1/contacts", json=payload, headers=headers)
    assert response.status_code == 200, response.text
    return response.json()


def test_contacts_are_created_with_tags_and_company_and_read_back(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-create")
    headers = Seed.headers(owner["access_token"])
    company = seed.company(owner["tenant_id"], "Umbrella")

    created = _create_contact(
        client,
        headers,
        first_name="Grace",
        last_name="Hopper",
        email="grace@example.com",
        phone="+15550900",
        job_title="Admiral",
        company_id=str(company),
        tags=["vip", "navy"],
    )

    assert created["company_id"] == str(company)
    fetched = client.get(f"/api/v1/contacts/{created['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["tags"] == ["vip", "navy"]
    assert fetched.json()["job_title"] == "Admiral"


def test_a_contact_cannot_point_at_a_company_from_another_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-company")
    other = seed.owner("cov-contact-company-other")
    foreign = seed.company(other["tenant_id"], "Rival")

    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Eve", "company_id": str(foreign)},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Referenced record was not found in this workspace"


def test_the_contact_list_searches_names_emails_and_phones(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-search")
    headers = Seed.headers(owner["access_token"])
    _create_contact(client, headers, first_name="Margaret", email="mags@example.com", phone="+15550111")
    _create_contact(client, headers, first_name="Dorothy", email="dot@example.org", phone="+15550222")

    def names(**params) -> list[str]:
        response = client.get("/api/v1/contacts", params=params, headers=headers)
        assert response.status_code == 200, response.text
        return sorted(item["first_name"] for item in response.json()["items"])

    assert names(search="marg") == ["Margaret"]
    assert names(search="example.org") == ["Dorothy"]
    assert names(search="+1555022") == ["Dorothy"]
    assert names(search="nobody") == []


def test_the_contact_list_filters_by_lead_status_and_archived_state(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-filter")
    headers = Seed.headers(owner["access_token"])
    hot = _create_contact(client, headers, first_name="Hot")
    _create_contact(client, headers, first_name="Cold")
    client.put(f"/api/v1/contacts/{hot['id']}", json={"lead_status": "qualified"}, headers=headers)
    archived = _create_contact(client, headers, first_name="Gone")
    update_row(Contact, archived["id"], is_active=False)

    def names(**params) -> list[str]:
        response = client.get("/api/v1/contacts", params=params, headers=headers)
        assert response.status_code == 200, response.text
        body = response.json()
        assert body["total"] == len(body["items"])
        return sorted(item["first_name"] for item in body["items"])

    assert names(lead_status="qualified") == ["Hot"]
    assert names(archived="true") == ["Gone"]
    assert names(archived="false") == ["Cold", "Hot"]
    assert names() == ["Cold", "Gone", "Hot"]


def test_the_contact_list_paginates_with_an_accurate_total(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-page")
    headers = Seed.headers(owner["access_token"])
    for name in ("One", "Two", "Three"):
        _create_contact(client, headers, first_name=name)

    response = client.get("/api/v1/contacts", params={"page": 2, "page_size": 2}, headers=headers).json()

    assert response["total"] == 3
    assert response["page"] == 2
    assert len(response["items"]) == 1


def test_a_contact_is_updated_and_its_company_is_checked(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-update")
    headers = Seed.headers(owner["access_token"])
    contact = _create_contact(client, headers, first_name="Old", email="old@example.com")
    company = seed.company(owner["tenant_id"], "Initech")

    updated = client.put(
        f"/api/v1/contacts/{contact['id']}",
        json={
            "first_name": "New",
            "lead_score": 82.5,
            "custom_fields": {"plan": "gold"},
            "company_id": str(company),
        },
        headers=headers,
    )

    assert updated.status_code == 200, updated.text
    body = updated.json()
    assert body["first_name"] == "New"
    assert body["email"] == "old@example.com"
    assert body["lead_score"] == 82.5
    assert body["custom_fields"] == {"plan": "gold"}
    assert body["company_id"] == str(company)

    bad = client.put(
        f"/api/v1/contacts/{contact['id']}", json={"company_id": str(uuid4())}, headers=headers
    )
    assert bad.status_code == 422


def test_unknown_contacts_are_not_found_for_read_update_and_delete(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-404")
    other = seed.owner("cov-contact-404-other")
    headers = Seed.headers(owner["access_token"])
    foreign = seed.contact(other["tenant_id"], "Outsider")
    missing = uuid4()

    for response in (
        client.get(f"/api/v1/contacts/{missing}", headers=headers),
        client.get(f"/api/v1/contacts/{foreign}", headers=headers),
        client.put(f"/api/v1/contacts/{foreign}", json={"first_name": "x"}, headers=headers),
        client.delete(f"/api/v1/contacts/{foreign}", headers=headers),
    ):
        assert response.status_code == 404
        assert response.json()["detail"] == "Contact not found"
    assert rows(Contact, Contact.id == foreign)[0].first_name == "Outsider"


def test_deleting_a_contact_is_limited_to_managers_and_owners(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-contact-delete")
    contact = _create_contact(client, Seed.headers(owner["access_token"]), first_name="Remove")
    sales = Seed.headers(seed.login(seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-contact-delete")))

    assert client.delete(f"/api/v1/contacts/{contact['id']}", headers=sales).status_code == 403

    removed = client.delete(f"/api/v1/contacts/{contact['id']}", headers=Seed.headers(owner["access_token"]))
    assert removed.status_code == 200
    assert removed.json() == {"status": "deleted"}
    assert rows(Contact, Contact.id == contact["id"]) == []


def _appointment_body(contact_id: str, **overrides) -> dict:
    start = utc_now() + timedelta(days=2)
    body = {
        "contact_id": contact_id,
        "title": "Fitting",
        "start_time": start.isoformat(),
        "end_time": (start + timedelta(hours=1)).isoformat(),
        "timezone": "Europe/London",
        "description": "Bring documents",
        "assigned_to": "Dr Smith",
    }
    body.update(overrides)
    return body


def test_an_appointment_is_booked_for_a_contact_and_can_be_read(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-appt-create")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Booker")

    response = client.post("/api/v1/appointments", json=_appointment_body(str(contact)), headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["contact_id"] == str(contact)
    assert body["timezone"] == "Europe/London"
    fetched = client.get(f"/api/v1/appointments/{body['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["title"] == "Fitting"


def test_an_appointment_for_a_contact_in_another_workspace_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-appt-foreign")
    other = seed.owner("cov-appt-foreign-other")
    foreign = seed.contact(other["tenant_id"], "Stranger")

    response = client.post(
        "/api/v1/appointments",
        json=_appointment_body(str(foreign)),
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "Referenced record was not found in this workspace"


def test_appointments_are_listed_by_status_in_start_order(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-appt-list")
    headers = Seed.headers(owner["access_token"])
    contact = str(seed.contact(owner["tenant_id"], "Lister"))
    later = client.post(
        "/api/v1/appointments",
        json=_appointment_body(contact, title="Later", start_time=(utc_now() + timedelta(days=9)).isoformat(),
                               end_time=(utc_now() + timedelta(days=9, hours=1)).isoformat()),
        headers=headers,
    ).json()
    sooner = client.post(
        "/api/v1/appointments",
        json=_appointment_body(contact, title="Sooner"),
        headers=headers,
    ).json()
    client.put(f"/api/v1/appointments/{later['id']}", json={"status": "cancelled"}, headers=headers)

    everything = client.get("/api/v1/appointments", headers=headers).json()
    cancelled = client.get("/api/v1/appointments", params={"status": "cancelled"}, headers=headers).json()

    assert [item["title"] for item in everything["items"]] == ["Sooner", "Later"]
    assert everything["total"] == 2
    assert [item["id"] for item in cancelled["items"]] == [later["id"]]
    assert sooner["id"] != later["id"]


def test_an_appointment_is_updated_and_unknown_ones_are_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-appt-update")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Updater")
    booked = client.post("/api/v1/appointments", json=_appointment_body(str(contact)), headers=headers).json()

    updated = client.put(
        f"/api/v1/appointments/{booked['id']}",
        json={"title": "Rescheduled", "description": None},
        headers=headers,
    )

    assert updated.status_code == 200, updated.text
    assert updated.json()["title"] == "Rescheduled"
    stored = rows(Appointment, Appointment.id == booked["id"])[0]
    assert stored.title == "Rescheduled"
    assert stored.description is None

    missing = client.put(f"/api/v1/appointments/{uuid4()}", json={"title": "x"}, headers=headers)
    assert missing.status_code == 404
    assert missing.json()["detail"] == "Appointment not found"


def test_an_appointment_can_be_deleted_by_a_manager_but_not_a_salesperson(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-appt-delete")
    headers = Seed.headers(owner["access_token"])
    contact = seed.contact(owner["tenant_id"], "Deleter")
    booked = client.post("/api/v1/appointments", json=_appointment_body(str(contact)), headers=headers).json()
    sales = Seed.headers(seed.login(seed.member(owner["tenant_id"], RoleEnum.SALES, "cov-appt-delete")))

    assert client.delete(f"/api/v1/appointments/{booked['id']}", headers=sales).status_code == 403

    removed = client.delete(f"/api/v1/appointments/{booked['id']}", headers=headers)
    assert removed.status_code == 200
    assert removed.json() == {"status": "deleted"}
    assert client.delete(f"/api/v1/appointments/{booked['id']}", headers=headers).status_code == 404
    assert client.get(f"/api/v1/appointments/{booked['id']}", headers=headers).status_code == 404
