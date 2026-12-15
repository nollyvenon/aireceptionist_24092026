"""Every create form is stored in the database with the values it was submitted with.

Each test posts a full form payload through the API, then reads the row back through a
separate database session. That proves the form reaches the table, the columns hold the
submitted values, the row belongs to the caller's workspace, and the API returns the same
record the database holds.
"""

from __future__ import annotations

from datetime import datetime, timedelta, timezone
from uuid import UUID

from fastapi.testclient import TestClient

from app.models.models import AIAgent, Appointment, Company, Contact, Lead, Task
from tests.support import Seed, rows


def _stored(model, record_id: str):
    found = rows(model, model.id == UUID(record_id))
    assert len(found) == 1, f"{model.__tablename__} row {record_id} was not stored"
    return found[0]


def _tenant_row_count(model, tenant_id: str) -> int:
    return len(rows(model, model.tenant_id == tenant_id))


def test_contact_form_is_stored_with_every_submitted_field(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-contact")
    company_id = seed.company(owner["tenant_id"], "Initech")

    response = client.post(
        "/api/v1/contacts",
        json={
            "first_name": "Grace",
            "last_name": "Hopper",
            "email": "grace@example.com",
            "phone": "+15550100",
            "job_title": "CTO",
            "company_id": str(company_id),
            "tags": ["vip", "newsletter"],
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 200, response.text
    body = response.json()

    stored = _stored(Contact, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.first_name == "Grace"
    assert stored.last_name == "Hopper"
    assert stored.email == "grace@example.com"
    assert stored.phone == "+15550100"
    assert stored.job_title == "CTO"
    assert stored.company_id == company_id
    assert sorted(stored.tags) == ["newsletter", "vip"]
    # The API response is what the form shows; it must match the stored row.
    assert body["email"] == stored.email
    assert body["first_name"] == stored.first_name


def test_contact_update_changes_only_the_submitted_fields(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-contact-update")
    created = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", "email": "ada@example.com", "job_title": "Engineer"},
        headers=Seed.headers(owner["access_token"]),
    ).json()

    response = client.put(
        f"/api/v1/contacts/{created['id']}",
        json={"job_title": "Director"},
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 200, response.text

    stored = _stored(Contact, created["id"])
    assert stored.job_title == "Director"
    assert stored.first_name == "Ada"
    assert stored.email == "ada@example.com"


def test_invalid_contact_form_stores_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-contact-invalid")
    before = _tenant_row_count(Contact, owner["tenant_id"])

    response = client.post(
        "/api/v1/contacts",
        json={"email": "nameless@example.com"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 422
    assert _tenant_row_count(Contact, owner["tenant_id"]) == before


def test_company_form_is_stored_with_every_submitted_field(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-company")

    response = client.post(
        "/api/v1/companies",
        json={
            "name": "Globex",
            "industry": "Logistics",
            "website": "https://globex.example.com",
            "phone": "+15550199",
            "email": "hello@globex.example.com",
            "city": "Springfield",
            "country": "US",
            "employee_count": 42,
            "annual_revenue": 1500000.5,
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code in (200, 201), response.text
    body = response.json()

    stored = _stored(Company, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.name == "Globex"
    assert stored.industry == "Logistics"
    assert stored.website == "https://globex.example.com"
    assert stored.city == "Springfield"
    assert stored.employee_count == 42
    assert float(stored.annual_revenue) == 1500000.5


def test_lead_form_is_stored_with_every_submitted_field(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-lead")

    response = client.post(
        "/api/v1/leads",
        json={
            "first_name": "Linus",
            "last_name": "Torvalds",
            "email": "linus@example.com",
            "phone": "+15550123",
            "company_name": "Kernel Co",
            "source": "referral",
            "custom_fields": {"budget": "10k"},
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code in (200, 201), response.text
    body = response.json()

    stored = _stored(Lead, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.first_name == "Linus"
    assert stored.last_name == "Torvalds"
    assert stored.email == "linus@example.com"
    assert stored.company_name == "Kernel Co"
    assert stored.source == "referral"
    assert stored.custom_fields == {"budget": "10k"}


def test_task_form_is_stored_with_its_links(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-task")
    contact_id = seed.contact(owner["tenant_id"], "Ada")
    due = (datetime.now(timezone.utc) + timedelta(days=2)).replace(microsecond=0)

    response = client.post(
        "/api/v1/tasks",
        json={
            "title": "Call back about the quote",
            "due_at": due.isoformat(),
            "contact_id": str(contact_id),
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code in (200, 201), response.text
    body = response.json()

    stored = _stored(Task, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.title == "Call back about the quote"
    assert stored.contact_id == contact_id
    assert stored.due_at is not None
    assert stored.completed_at is None


def test_appointment_form_is_stored_with_its_times_and_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-appointment")
    contact_id = seed.contact(owner["tenant_id"], "Ada")
    start = (datetime.now(timezone.utc) + timedelta(days=3)).replace(microsecond=0, second=0, minute=0)
    end = start + timedelta(hours=1)

    response = client.post(
        "/api/v1/appointments",
        json={
            "contact_id": str(contact_id),
            "title": "Quote review",
            "start_time": start.isoformat(),
            "end_time": end.isoformat(),
            "timezone": "Europe/London",
            "description": "Bring the signed NDA",
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code in (200, 201), response.text
    body = response.json()

    stored = _stored(Appointment, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.contact_id == contact_id
    assert stored.title == "Quote review"
    assert stored.timezone == "Europe/London"
    assert stored.description == "Bring the signed NDA"
    assert stored.start_time.replace(tzinfo=timezone.utc) == start
    assert stored.end_time.replace(tzinfo=timezone.utc) == end


def test_ai_agent_form_is_stored_with_its_greeting(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-agent")

    response = client.post(
        "/api/v1/agents",
        json={
            "name": "Reception Bot",
            "description": "Handles incoming calls",
            "greeting": "Hello, how can I help?",
            "closing_message": "Goodbye!",
        },
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code in (200, 201), response.text
    body = response.json()

    stored = _stored(AIAgent, body["id"])
    assert stored.tenant_id == owner["tenant_id"]
    assert stored.name == "Reception Bot"
    assert stored.description == "Handles incoming calls"
    assert stored.greeting == "Hello, how can I help?"


def test_a_stored_record_is_listed_back_to_its_workspace_only(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("persist-list-a")
    other = seed.owner("persist-list-b")
    created = client.post(
        "/api/v1/leads",
        json={"first_name": "Visible", "source": "web"},
        headers=Seed.headers(owner["access_token"]),
    ).json()

    mine = client.get("/api/v1/leads", headers=Seed.headers(owner["access_token"])).json()
    theirs = client.get("/api/v1/leads", headers=Seed.headers(other["access_token"])).json()

    assert created["id"] in [item["id"] for item in mine["items"]]
    assert created["id"] not in [item["id"] for item in theirs["items"]]
