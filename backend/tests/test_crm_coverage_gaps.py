"""Remaining CRM branches: validator guards, the export row cap, a pipeline without stages,
the open-task filter, and the defensive guards reached by calling the helpers directly."""

import pytest
from fastapi.testclient import TestClient

from app.api.v1 import contact_tools
from app.models.models import Pipeline
from app.services.activity_log import stage_activity
from app.services.contact_csv import _cell
from tests.support import Seed, update_row


def _h(token: str) -> dict:
    return Seed.headers(token)


def test_lead_create_rejects_a_blank_first_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-lead-blank")

    response = client.post("/api/v1/leads", json={"first_name": "   "}, headers=_h(owner["access_token"]))

    assert response.status_code == 422


def test_lead_update_rejects_an_unknown_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-lead-status")
    headers = _h(owner["access_token"])
    lead = client.post("/api/v1/leads", json={"first_name": "Ada"}, headers=headers).json()

    response = client.patch(f"/api/v1/leads/{lead['id']}", json={"status": "bogus"}, headers=headers)

    assert response.status_code == 422


def test_deal_create_rejects_a_lowercase_currency(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-deal-currency")
    headers = _h(owner["access_token"])
    pipeline = client.post("/api/v1/pipelines", json={"name": "Sales"}, headers=headers).json()

    response = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "Renewal", "currency": "usd"},
        headers=headers,
    )

    assert response.status_code == 422


def test_deal_create_refuses_a_pipeline_without_stages(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-deal-nostages")
    headers = _h(owner["access_token"])
    pipeline = client.post("/api/v1/pipelines", json={"name": "Empty"}, headers=headers).json()
    update_row(Pipeline, _uuid(pipeline["id"]), stages=[])

    response = client.post(
        "/api/v1/deals", json={"pipeline_id": pipeline["id"], "title": "Renewal"}, headers=headers
    )

    assert response.status_code == 422
    assert response.json()["detail"] == "The pipeline has no stages"


def test_export_refuses_when_the_workspace_exceeds_the_row_cap(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("acme-gap-export-cap")
    headers = _h(owner["access_token"])
    for name in ("Ada", "Grace", "Linus"):
        client.post("/api/v1/contacts", json={"first_name": name}, headers=headers)
    monkeypatch.setattr(contact_tools, "EXPORT_ROW_LIMIT", 2)

    response = client.get("/api/v1/contacts/export.csv", headers=headers)

    assert response.status_code == 422
    assert "more than 2 contacts" in response.json()["detail"]


def test_task_list_filters_to_open_tasks(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-task-open")
    headers = _h(owner["access_token"])
    open_task = client.post("/api/v1/tasks", json={"title": "Open one"}, headers=headers).json()
    done = client.post("/api/v1/tasks", json={"title": "Done one"}, headers=headers).json()
    client.post(f"/api/v1/tasks/{done['id']}/complete", headers=headers)

    body = client.get("/api/v1/tasks?status=open", headers=headers).json()

    assert [t["id"] for t in body["items"]] == [open_task["id"]]


def test_cell_passes_none_through_unchanged() -> None:
    assert _cell(None) is None


def test_stage_activity_rejects_an_unknown_kind() -> None:
    with pytest.raises(ValueError, match="unknown activity kind"):
        stage_activity(None, tenant_id=None, kind="bogus", subject="x")  # type: ignore[arg-type]


def _uuid(value: str):
    from uuid import UUID

    return UUID(value)


def test_company_patch_refuses_an_explicit_null_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-gap-company-null")
    headers = _h(owner["access_token"])
    company = client.post("/api/v1/companies", json={"name": "Hooli"}, headers=headers).json()

    response = client.patch(f"/api/v1/companies/{company['id']}", json={"name": None}, headers=headers)

    assert response.status_code == 422
    assert client.get(f"/api/v1/companies/{company['id']}", headers=headers).json()["name"] == "Hooli"
