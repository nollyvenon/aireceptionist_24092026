"""The CRM feature gate, and the companies API."""

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from tests.support import Seed, rows
from app.models.models import Company, Contact

GATED_PATHS = [
    "/api/v1/companies",
    "/api/v1/leads",
    "/api/v1/pipelines",
    "/api/v1/deals",
    "/api/v1/tasks",
    "/api/v1/activities",
    "/api/v1/contacts/duplicates",
]


@pytest.mark.parametrize("path", GATED_PATHS)
def test_crm_routes_answer_404_while_the_module_is_disabled(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch, path: str
) -> None:
    owner = seed.owner("acme-gate-off")
    monkeypatch.setattr(settings, "CRM_MODULE_ENABLED", False)

    response = client.get(path, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
    assert response.json() == {"detail": "Not found"}


def test_contacts_and_calls_are_not_behind_the_crm_gate(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-gate-core")
    monkeypatch.setattr(settings, "CRM_MODULE_ENABLED", False)

    response = client.get("/api/v1/contacts", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200


def _company(client: TestClient, token: str, **fields) -> dict:
    body = {"name": "Globex", **fields}
    response = client.post("/api/v1/companies", json=body, headers=Seed.headers(token))
    assert response.status_code == 201, response.text
    return response.json()


def test_company_create_read_update_round_trip(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-crud")
    token = owner["access_token"]

    created = _company(client, token, name="  Initech  ", industry="Software", tags=["enterprise"])
    assert created["name"] == "Initech"
    assert created["tags"] == ["enterprise"]

    fetched = client.get(f"/api/v1/companies/{created['id']}", headers=Seed.headers(token))
    assert fetched.status_code == 200
    assert fetched.json()["industry"] == "Software"

    updated = client.patch(
        f"/api/v1/companies/{created['id']}",
        json={"industry": "Fintech"},
        headers=Seed.headers(token),
    )
    assert updated.status_code == 200
    assert updated.json()["industry"] == "Fintech"
    assert updated.json()["name"] == "Initech"


def test_company_name_cannot_be_blank(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-blank")

    response = client.post("/api/v1/companies", json={"name": "   "}, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 422


def test_company_list_searches_by_name_and_paginates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-list")
    token = owner["access_token"]
    for name in ("Alpha Labs", "Beta Works", "Alpha Foods"):
        _company(client, token, name=name)

    response = client.get("/api/v1/companies?search=alpha&page_size=1", headers=Seed.headers(token))

    body = response.json()
    assert body["total"] == 2
    assert len(body["items"]) == 1
    assert body["items"][0]["name"] == "Alpha Foods"


def test_company_delete_keeps_contacts_and_detaches_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-delete")
    token = owner["access_token"]
    company = _company(client, token, name="Umbrella")
    contact = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", "company_id": company["id"]},
        headers=Seed.headers(token),
    ).json()

    response = client.delete(f"/api/v1/companies/{company['id']}", headers=Seed.headers(token))

    assert response.status_code == 200
    assert rows(Company, Company.id == company["id"]) == []
    kept = rows(Contact, Contact.id == contact["id"])
    assert len(kept) == 1
    assert kept[0].company_id is None


def test_sales_can_create_but_only_managers_delete_companies(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-roles")
    sales = seed.login(seed.member(owner["tenant_id"], "sales", "acme-company-roles"))
    company = _company(client, owner["access_token"], name="Hooli")

    created_by_sales = client.post("/api/v1/companies", json={"name": "Pied Piper"}, headers=Seed.headers(sales))
    deleted_by_sales = client.delete(f"/api/v1/companies/{company['id']}", headers=Seed.headers(sales))

    assert created_by_sales.status_code == 201
    assert deleted_by_sales.status_code == 403


def test_viewer_can_read_companies_but_not_change_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-company-viewer"))
    company = _company(client, owner["access_token"], name="Stark")

    read = client.get(f"/api/v1/companies/{company['id']}", headers=Seed.headers(viewer))
    changed = client.patch(f"/api/v1/companies/{company['id']}", json={"name": "Wayne"}, headers=Seed.headers(viewer))

    assert read.status_code == 200
    assert changed.status_code == 403


def test_company_from_another_workspace_is_not_found(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-company-isolation")
    globex = seed.owner("globex-company-isolation")
    company = _company(client, acme["access_token"], name="Private Co")
    headers = Seed.headers(globex["access_token"])

    assert client.get(f"/api/v1/companies/{company['id']}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/companies/{company['id']}", json={"name": "x"}, headers=headers).status_code == 404
    assert client.delete(f"/api/v1/companies/{company['id']}", headers=headers).status_code == 404
    listed = client.get("/api/v1/companies", headers=headers).json()
    assert listed["total"] == 0


def test_company_custom_fields_are_stored(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-company-custom")
    company = _company(client, owner["access_token"], name="Custom", custom_fields={"region": "EMEA"})

    assert company["custom_fields"] == {"region": "EMEA"}
