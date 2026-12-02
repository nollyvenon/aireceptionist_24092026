"""A record may only reference other records in the same tenant."""

from uuid import uuid4

from fastapi.testclient import TestClient

from tests.support import Seed


def _appointment_payload(contact_id: str) -> dict:
    return {
        "contact_id": contact_id,
        "title": "Consultation",
        "start_time": "2030-01-01T09:00:00",
        "end_time": "2030-01-01T09:30:00",
    }


def test_appointment_accepts_contact_from_same_tenant(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    contact_id = seed.contact(acme["tenant_id"])

    response = client.post(
        "/api/v1/appointments",
        json=_appointment_payload(str(contact_id)),
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 200, response.text


def test_appointment_rejects_contact_from_another_tenant(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    globex_tenant = seed.tenant("globex")
    foreign_contact = seed.contact(globex_tenant)

    response = client.post(
        "/api/v1/appointments",
        json=_appointment_payload(str(foreign_contact)),
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_contact_rejects_company_from_another_tenant(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    foreign_company = seed.company(seed.tenant("globex"))

    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", "company_id": str(foreign_company)},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_phone_number_rejects_agent_from_another_tenant(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    foreign_agent = seed.agent(seed.tenant("globex"))

    response = client.post(
        "/api/v1/phone-numbers",
        json={"number": "+15550100001", "ai_agent_id": str(foreign_agent)},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_knowledge_base_rejects_agent_from_another_tenant(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme")
    foreign_agent = seed.agent(seed.tenant("globex"))

    response = client.post(
        "/api/v1/knowledge-base",
        json={
            "title": "Opening hours",
            "content": "Mon-Fri 9-5",
            "document_type": "faq",
            "ai_agent_id": str(foreign_agent),
        },
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_foreign_and_missing_references_are_indistinguishable(client: TestClient, seed: Seed) -> None:
    """Responses must not reveal whether a record exists in another tenant."""
    acme = seed.owner("acme")
    foreign_contact = seed.contact(seed.tenant("globex"))
    headers = Seed.headers(acme["access_token"])

    foreign = client.post(
        "/api/v1/appointments",
        json=_appointment_payload(str(foreign_contact)),
        headers=headers,
    )
    missing = client.post(
        "/api/v1/appointments",
        json=_appointment_payload(str(uuid4())),
        headers=headers,
    )

    assert foreign.status_code == missing.status_code == 422
    assert foreign.json() == missing.json()
