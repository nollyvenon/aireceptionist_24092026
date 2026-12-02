"""Leads: capture, explainable scoring, overrides, and conversion into contacts."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Company, Contact, Lead
from tests.support import Seed, rows


def _lead(client: TestClient, token: str, **fields) -> dict:
    body = {"first_name": "Ada", **fields}
    response = client.post("/api/v1/leads", json=body, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_a_complete_lead_scores_100_with_each_rule_explained(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-score")

    lead = _lead(
        client,
        owner["access_token"],
        last_name="Lovelace",
        email="ada@example.com",
        phone="+15550001",
        company_name="Analytical Engines",
        source="referral",
    )

    assert lead["score"] == 100
    assert lead["effective_score"] == 100
    assert {f["rule"] for f in lead["score_factors"]} == {
        "Has an email address",
        "Has a phone number",
        "Company name given",
        "High-intent source",
        "Last name given",
    }
    assert sum(f["points"] for f in lead["score_factors"]) == lead["score"]


def test_a_bare_lead_scores_zero_and_lists_no_factors(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-bare")

    lead = _lead(client, owner["access_token"], source="billboard")

    assert lead["score"] == 0
    assert lead["score_factors"] == []


def test_patching_contact_details_recalculates_the_score(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-recalc")
    lead = _lead(client, owner["access_token"])

    updated = client.patch(
        f"/api/v1/leads/{lead['id']}",
        json={"email": "ada@example.com"},
        headers=Seed.headers(owner["access_token"]),
    ).json()

    assert updated["score"] == 30


def test_a_manual_override_wins_until_it_is_cleared(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-override")
    token = owner["access_token"]
    lead = _lead(client, token, email="ada@example.com")

    overridden = client.patch(
        f"/api/v1/leads/{lead['id']}", json={"score_override": 90}, headers=Seed.headers(token)
    ).json()
    assert overridden["score"] == 30
    assert overridden["score_override"] == 90
    assert overridden["effective_score"] == 90

    cleared = client.patch(
        f"/api/v1/leads/{lead['id']}", json={"score_override": None}, headers=Seed.headers(token)
    ).json()
    assert cleared["score_override"] is None
    assert cleared["effective_score"] == 30


def test_score_override_must_be_between_0_and_100(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-range")
    lead = _lead(client, owner["access_token"])

    response = client.patch(
        f"/api/v1/leads/{lead['id']}", json={"score_override": 101}, headers=Seed.headers(owner["access_token"])
    )

    assert response.status_code == 422


def test_lead_list_orders_by_effective_score_and_filters_by_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-list")
    token = owner["access_token"]
    cold = _lead(client, token, first_name="Cold")
    warm = _lead(client, token, first_name="Warm", email="warm@example.com", phone="+1")
    client.patch(f"/api/v1/leads/{cold['id']}", json={"status": "junk"}, headers=Seed.headers(token))

    everyone = client.get("/api/v1/leads", headers=Seed.headers(token)).json()
    assert [item["id"] for item in everyone["items"]] == [warm["id"], cold["id"]]

    junk = client.get("/api/v1/leads?status=junk", headers=Seed.headers(token)).json()
    assert [item["id"] for item in junk["items"]] == [cold["id"]]


def test_lead_list_rejects_an_unknown_status_filter(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-badfilter")

    response = client.get("/api/v1/leads?status=imaginary", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 422


def test_lead_status_cannot_be_set_to_converted_by_hand(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-manualconvert")
    lead = _lead(client, owner["access_token"])

    response = client.patch(
        f"/api/v1/leads/{lead['id']}", json={"status": "converted"}, headers=Seed.headers(owner["access_token"])
    )

    assert response.status_code == 422


def test_owner_must_belong_to_the_same_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-lead-owner")
    globex = seed.owner("globex-lead-owner")

    response = client.post(
        "/api/v1/leads",
        json={"first_name": "Ada", "owner_id": str(globex["user_id"])},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


def test_viewer_cannot_create_leads(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-lead-viewer"))

    response = client.post("/api/v1/leads", json={"first_name": "Ada"}, headers=Seed.headers(viewer))

    assert response.status_code == 403


def test_converting_a_lead_creates_a_contact_company_and_timeline_entry(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-convert")
    token = owner["access_token"]
    lead = _lead(
        client,
        token,
        last_name="Lovelace",
        email="ada@example.com",
        phone="+15550001",
        company_name="Analytical Engines",
        source="referral",
        custom_fields={"plan_interest": "pro"},
    )

    response = client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token))

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["lead"]["status"] == "converted"
    assert body["lead"]["contact_id"] == body["contact_id"]
    assert body["company_id"] is not None

    contacts = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert len(contacts) == 1
    assert contacts[0].email == "ada@example.com"
    assert contacts[0].lead_status == "qualified"
    assert contacts[0].custom_fields == {"plan_interest": "pro"}
    assert str(contacts[0].company_id) == body["company_id"]
    assert len(rows(Company, Company.tenant_id == owner["tenant_id"])) == 1

    timeline = client.get(
        f"/api/v1/activities?contact_id={body['contact_id']}", headers=Seed.headers(token)
    ).json()
    assert timeline["items"][0]["subject"] == "Lead converted to contact"
    assert timeline["items"][0]["kind"] == "system"


def test_converting_reuses_an_existing_company_and_contact_with_the_same_email(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-reuse")
    token = owner["access_token"]
    existing_company = seed.company(owner["tenant_id"], "Analytical Engines")
    existing_contact = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", "email": "ADA@example.com"},
        headers=Seed.headers(token),
    ).json()
    lead = _lead(client, token, email="ada@example.com", company_name="analytical engines")

    body = client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token)).json()

    assert body["contact_id"] == existing_contact["id"]
    assert body["company_id"] == str(existing_company)
    assert len(rows(Contact, Contact.tenant_id == owner["tenant_id"])) == 1
    assert len(rows(Company, Company.tenant_id == owner["tenant_id"])) == 1


def test_a_lead_cannot_be_converted_twice(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-twice")
    token = owner["access_token"]
    lead = _lead(client, token)
    client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token))

    response = client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token))

    assert response.status_code == 409


def test_a_junk_lead_cannot_be_converted(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-junk")
    token = owner["access_token"]
    lead = _lead(client, token)
    client.patch(f"/api/v1/leads/{lead['id']}", json={"status": "junk"}, headers=Seed.headers(token))

    response = client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token))

    assert response.status_code == 409
    assert rows(Contact, Contact.tenant_id == owner["tenant_id"]) == []


def test_a_converted_lead_keeps_its_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-keep")
    token = owner["access_token"]
    lead = _lead(client, token)
    client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token))

    response = client.patch(f"/api/v1/leads/{lead['id']}", json={"status": "new"}, headers=Seed.headers(token))

    assert response.status_code == 409


def test_deleting_a_converted_lead_keeps_the_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-delete")
    token = owner["access_token"]
    lead = _lead(client, token, email="ada@example.com")
    converted = client.post(f"/api/v1/leads/{lead['id']}/convert", headers=Seed.headers(token)).json()

    response = client.delete(f"/api/v1/leads/{lead['id']}", headers=Seed.headers(token))

    assert response.status_code == 200
    assert rows(Lead, Lead.id == lead["id"]) == []
    assert len(rows(Contact, Contact.id == converted["contact_id"])) == 1


def test_lead_from_another_workspace_is_not_found(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-lead-isolation")
    globex = seed.owner("globex-lead-isolation")
    lead = _lead(client, acme["access_token"])
    headers = Seed.headers(globex["access_token"])

    assert client.get(f"/api/v1/leads/{lead['id']}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/leads/{lead['id']}", json={"status": "junk"}, headers=headers).status_code == 404
    assert client.post(f"/api/v1/leads/{lead['id']}/convert", headers=headers).status_code == 404
    assert client.delete(f"/api/v1/leads/{lead['id']}", headers=headers).status_code == 404


def test_lead_get_for_a_missing_id_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-lead-missing")

    response = client.get(f"/api/v1/leads/{uuid4()}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
