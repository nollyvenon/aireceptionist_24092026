"""Branches of the CRM routers that the main API tests do not reach: not-found paths, cross-workspace
references on update, filters, single-record reads, and blank-value guards."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import User
from tests.support import Seed, rows


def _h(token: str) -> dict:
    return Seed.headers(token)


def _pipeline(client: TestClient, token: str) -> dict:
    return client.post("/api/v1/pipelines", json={"name": "Sales"}, headers=_h(token)).json()


def _deal(client: TestClient, token: str, pipeline_id: str, **fields) -> dict:
    body = {"pipeline_id": pipeline_id, "title": "Renewal", **fields}
    response = client.post("/api/v1/deals", json=body, headers=_h(token))
    assert response.status_code == 201, response.text
    return response.json()


def _lead(client: TestClient, token: str, **fields) -> dict:
    response = client.post("/api/v1/leads", json={"first_name": "Ada", **fields}, headers=_h(token))
    assert response.status_code == 201, response.text
    return response.json()


def _task(client: TestClient, token: str, **fields) -> dict:
    response = client.post("/api/v1/tasks", json={"title": "Call", **fields}, headers=_h(token))
    assert response.status_code == 201, response.text
    return response.json()


# ---- companies ----------------------------------------------------------------------------

def test_company_get_and_patch_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-company-missing")
    headers = _h(owner["access_token"])
    missing = uuid4()

    assert client.get(f"/api/v1/companies/{missing}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/companies/{missing}", json={"name": "x"}, headers=headers).status_code == 404
    assert client.delete(f"/api/v1/companies/{missing}", headers=headers).status_code == 404


def test_company_rename_to_blank_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-company-blank")
    headers = _h(owner["access_token"])
    company = client.post("/api/v1/companies", json={"name": "Hooli"}, headers=headers).json()

    response = client.patch(f"/api/v1/companies/{company['id']}", json={"name": "   "}, headers=headers)

    assert response.status_code == 422


# ---- leads --------------------------------------------------------------------------------

def test_lead_get_and_delete_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-missing")
    headers = _h(owner["access_token"])

    assert client.delete(f"/api/v1/leads/{uuid4()}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/leads/{uuid4()}", json={"status": "junk"}, headers=headers).status_code == 404


def test_lead_owner_from_another_workspace_is_refused_on_update(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-lead-owner")
    globex = seed.owner("globex-br-lead-owner")
    lead = _lead(client, acme["access_token"])

    response = client.patch(
        f"/api/v1/leads/{lead['id']}",
        json={"owner_id": str(globex["user_id"])},
        headers=_h(acme["access_token"]),
    )

    assert response.status_code == 422


def test_lead_owner_within_the_workspace_is_accepted_on_update(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-owner-ok")
    rec_email = seed.member(owner["tenant_id"], "receptionist", "acme-br-lead-owner-ok")
    rec_id = str(rows(User, User.email == rec_email)[0].id)
    lead = _lead(client, owner["access_token"])

    response = client.patch(f"/api/v1/leads/{lead['id']}", json={"owner_id": rec_id}, headers=_h(owner["access_token"]))

    assert response.status_code == 200
    assert response.json()["owner_id"] == rec_id


def test_lead_converted_status_check_runs_before_other_changes(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-convert-status")
    headers = _h(owner["access_token"])
    lead = _lead(client, owner["access_token"], email="ada@example.com")
    client.post(f"/api/v1/leads/{lead['id']}/convert", headers=headers)

    response = client.patch(f"/api/v1/leads/{lead['id']}", json={"status": "contacted"}, headers=headers)

    assert response.status_code == 409


def test_lead_cannot_be_patched_to_converted(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-to-converted")
    lead = _lead(client, owner["access_token"])

    response = client.patch(
        f"/api/v1/leads/{lead['id']}", json={"status": "converted"}, headers=_h(owner["access_token"])
    )

    assert response.status_code == 422


def test_lead_convert_for_a_missing_id_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-convert-missing")

    assert client.post(f"/api/v1/leads/{uuid4()}/convert", headers=_h(owner["access_token"])).status_code == 404


def test_lead_list_searches_by_name_and_company(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-lead-search")
    headers = _h(owner["access_token"])
    _lead(client, owner["access_token"], first_name="Ada", company_name="Analytical")
    _lead(client, owner["access_token"], first_name="Grace", email="grace@navy.example.com")

    by_company = client.get("/api/v1/leads?search=analytical", headers=headers).json()
    by_email = client.get("/api/v1/leads?search=navy", headers=headers).json()
    by_name = client.get("/api/v1/leads?search=ada", headers=headers).json()

    assert by_company["total"] == 1
    assert by_email["total"] == 1
    assert by_name["total"] == 1


# ---- pipelines ----------------------------------------------------------------------------

def test_pipeline_get_and_update_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-pipe-missing")
    headers = _h(owner["access_token"])

    assert client.get(f"/api/v1/pipelines/{uuid4()}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/pipelines/{uuid4()}", json={"name": "x"}, headers=headers).status_code == 404


def test_pipeline_get_returns_its_stages(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-pipe-get")
    pipeline = _pipeline(client, owner["access_token"])

    response = client.get(f"/api/v1/pipelines/{pipeline['id']}", headers=_h(owner["access_token"]))

    assert response.status_code == 200
    assert response.json()["name"] == "Sales"
    assert len(response.json()["stages"]) == 4


def test_pipeline_patch_with_an_empty_body_changes_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-pipe-noop")
    pipeline = _pipeline(client, owner["access_token"])

    response = client.patch(f"/api/v1/pipelines/{pipeline['id']}", json={}, headers=_h(owner["access_token"]))

    assert response.status_code == 200
    assert response.json()["name"] == "Sales"


def test_pipeline_patch_with_null_name_and_stages_is_ignored(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-pipe-nulls")
    pipeline = _pipeline(client, owner["access_token"])

    response = client.patch(
        f"/api/v1/pipelines/{pipeline['id']}",
        json={"name": None, "stages": None},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Sales"
    assert len(response.json()["stages"]) == 4


def test_pipeline_stage_update_leaves_deals_in_unchanged_stages_alone(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-pipe-untouched")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"], stage_key="new")

    stages = [dict(s, probability=s["probability"]) for s in pipeline["stages"]]
    client.patch(f"/api/v1/pipelines/{pipeline['id']}", json={"stages": stages}, headers=_h(token))

    refreshed = client.get(f"/api/v1/deals/{deal['id']}", headers=_h(token)).json()
    assert refreshed["probability"] == 10


# ---- deals --------------------------------------------------------------------------------

def test_deal_get_and_actions_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-missing")
    headers = _h(owner["access_token"])
    missing = uuid4()

    assert client.get(f"/api/v1/deals/{missing}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/deals/{missing}", json={"title": "x"}, headers=headers).status_code == 404
    assert client.post(f"/api/v1/deals/{missing}/stage", json={"stage_key": "new"}, headers=headers).status_code == 404
    assert client.post(f"/api/v1/deals/{missing}/lost", json={"reason": "x"}, headers=headers).status_code == 404


def test_deal_patch_ignores_blank_title_and_clears_the_amount(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-patch")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"], amount="50")

    response = client.patch(
        f"/api/v1/deals/{deal['id']}",
        json={"title": None, "currency": None, "amount": None},
        headers=_h(token),
    )

    body = response.json()
    assert response.status_code == 200
    assert body["title"] == "Renewal"
    assert body["currency"] == "USD"
    assert body["amount"] is None


def test_deal_patch_rejects_an_invalid_currency(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-currency")
    token = owner["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])

    response = client.patch(f"/api/v1/deals/{deal['id']}", json={"currency": "usd"}, headers=_h(token))

    assert response.status_code == 422


def test_deal_patch_trims_the_title(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-trim")
    token = owner["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])

    response = client.patch(f"/api/v1/deals/{deal['id']}", json={"title": "  Upsell  "}, headers=_h(token))

    assert response.json()["title"] == "Upsell"


def test_deal_patch_rejects_a_company_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-deal-company")
    globex = seed.owner("globex-br-deal-company")
    token = acme["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])
    foreign = seed.company(globex["tenant_id"], "Umbrella")

    response = client.patch(f"/api/v1/deals/{deal['id']}", json={"company_id": str(foreign)}, headers=_h(token))

    assert response.status_code == 422


def test_deal_patch_rejects_an_owner_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-deal-owner")
    globex = seed.owner("globex-br-deal-owner")
    token = acme["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])

    response = client.patch(
        f"/api/v1/deals/{deal['id']}", json={"owner_id": str(globex["user_id"])}, headers=_h(token)
    )

    assert response.status_code == 422


def test_deal_create_rejects_an_owner_and_company_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-deal-create-refs")
    globex = seed.owner("globex-br-deal-create-refs")
    token = acme["access_token"]
    pipeline = _pipeline(client, token)
    foreign_company = seed.company(globex["tenant_id"], "Initech")

    bad_owner = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "X", "owner_id": str(globex["user_id"])},
        headers=_h(token),
    )
    bad_company = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "X", "company_id": str(foreign_company)},
        headers=_h(token),
    )

    assert bad_owner.status_code == 422
    assert bad_company.status_code == 422


def test_deal_stage_move_to_a_stage_missing_from_the_pipeline_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-badstage")
    token = owner["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])

    response = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "ghost"}, headers=_h(token))

    assert response.status_code == 422


def test_deal_list_filters_by_owner_contact_and_pipeline(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-filters")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    contact = seed.contact(owner["tenant_id"], "Ada")
    tagged = _deal(client, token, pipeline["id"], owner_id=str(owner["user_id"]), contact_id=str(contact))
    _deal(client, token, pipeline["id"], title="Other")

    by_owner = client.get(f"/api/v1/deals?owner_id={owner['user_id']}", headers=_h(token)).json()
    by_contact = client.get(f"/api/v1/deals?contact_id={contact}", headers=_h(token)).json()
    by_pipeline = client.get(f"/api/v1/deals?pipeline_id={pipeline['id']}", headers=_h(token)).json()

    assert [d["id"] for d in by_owner["items"]] == [tagged["id"]]
    assert [d["id"] for d in by_contact["items"]] == [tagged["id"]]
    assert by_pipeline["total"] == 2


def test_deal_list_pages_through_results(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-paging")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    for i in range(3):
        _deal(client, token, pipeline["id"], title=f"Deal {i}")

    page = client.get("/api/v1/deals?page=2&page_size=2", headers=_h(token)).json()

    assert page["total"] == 3
    assert len(page["items"]) == 1


def test_forecast_for_an_empty_currency_filter_returns_zeroes(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-forecast-empty-currency")
    token = owner["access_token"]
    pipeline = _pipeline(client, token)
    _deal(client, token, pipeline["id"], amount="10", currency="USD")

    body = client.get(
        f"/api/v1/deals/forecast?pipeline_id={pipeline['id']}&currency=GBP", headers=_h(token)
    ).json()

    assert body["currency"] == "GBP"
    assert body["open_deals"] == 0
    assert body["open_amount"] == "0.00"


def test_deal_delete_for_a_missing_id_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-deal-delete-missing")

    assert client.delete(f"/api/v1/deals/{uuid4()}", headers=_h(owner["access_token"])).status_code == 404


# ---- tasks --------------------------------------------------------------------------------

def test_task_get_and_patch_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-task-missing")
    headers = _h(owner["access_token"])

    assert client.get(f"/api/v1/tasks/{uuid4()}", headers=headers).status_code == 404
    assert client.patch(f"/api/v1/tasks/{uuid4()}", json={"title": "x"}, headers=headers).status_code == 404
    assert client.post(f"/api/v1/tasks/{uuid4()}/complete", headers=headers).status_code == 404


def test_task_list_rejects_an_unknown_status_filter(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-task-status")

    response = client.get("/api/v1/tasks?status=maybe", headers=_h(owner["access_token"]))

    assert response.status_code == 422


def test_task_list_filters_by_contact_deal_and_assignee(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-task-filters")
    token = owner["access_token"]
    contact = seed.contact(owner["tenant_id"], "Ada")
    pipeline = _pipeline(client, token)
    deal = _deal(client, token, pipeline["id"])
    linked = _task(client, token, contact_id=str(contact), deal_id=deal["id"], assignee_id=str(owner["user_id"]))
    _task(client, token, title="Unlinked")

    by_contact = client.get(f"/api/v1/tasks?contact_id={contact}", headers=_h(token)).json()
    by_deal = client.get(f"/api/v1/tasks?deal_id={deal['id']}", headers=_h(token)).json()
    by_assignee = client.get(f"/api/v1/tasks?assignee_id={owner['user_id']}", headers=_h(token)).json()

    assert [t["id"] for t in by_contact["items"]] == [linked["id"]]
    assert [t["id"] for t in by_deal["items"]] == [linked["id"]]
    assert [t["id"] for t in by_assignee["items"]] == [linked["id"]]


def test_task_create_rejects_links_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-task-links")
    globex = seed.owner("globex-br-task-links")
    token = acme["access_token"]
    foreign_company = seed.company(globex["tenant_id"], "Initech")
    foreign_deal = _deal(client, globex["access_token"], _pipeline(client, globex["access_token"])["id"])
    foreign_assignee = str(globex["user_id"])

    by_company = client.post("/api/v1/tasks", json={"title": "x", "company_id": str(foreign_company)}, headers=_h(token))
    by_deal = client.post("/api/v1/tasks", json={"title": "x", "deal_id": foreign_deal["id"]}, headers=_h(token))
    by_assignee = client.post("/api/v1/tasks", json={"title": "x", "assignee_id": foreign_assignee}, headers=_h(token))

    assert by_company.status_code == 422
    assert by_deal.status_code == 422
    assert by_assignee.status_code == 422


def test_task_patch_rejects_a_foreign_contact(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-task-patch-ref")
    globex = seed.owner("globex-br-task-patch-ref")
    task = _task(client, acme["access_token"])
    foreign = seed.contact(globex["tenant_id"])

    response = client.patch(
        f"/api/v1/tasks/{task['id']}", json={"contact_id": str(foreign)}, headers=_h(acme["access_token"])
    )

    assert response.status_code == 422


def test_task_patch_can_set_and_change_the_due_time(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-task-due")
    task = _task(client, owner["access_token"])

    response = client.patch(
        f"/api/v1/tasks/{task['id']}",
        json={"due_at": "2027-06-01T08:00:00Z"},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 200
    assert response.json()["due_at"].startswith("2027-06-01T08:00:00")


def test_task_delete_for_a_missing_id_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-task-delete-missing")

    assert client.delete(f"/api/v1/tasks/{uuid4()}", headers=_h(owner["access_token"])).status_code == 404


# ---- activities ---------------------------------------------------------------------------

def test_activity_create_rejects_links_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-br-activity-links")
    globex = seed.owner("globex-br-activity-links")
    token = acme["access_token"]
    foreign_contact = seed.contact(globex["tenant_id"])
    foreign_company = seed.company(globex["tenant_id"], "Initech")
    pipeline = _pipeline(client, globex["access_token"])
    foreign_deal = _deal(client, globex["access_token"], pipeline["id"])

    by_contact = client.post("/api/v1/activities", json={"kind": "note", "body": "x", "contact_id": str(foreign_contact)}, headers=_h(token))
    by_company = client.post("/api/v1/activities", json={"kind": "note", "body": "x", "company_id": str(foreign_company)}, headers=_h(token))
    by_deal = client.post("/api/v1/activities", json={"kind": "note", "body": "x", "deal_id": foreign_deal["id"]}, headers=_h(token))

    assert by_contact.status_code == 422
    assert by_company.status_code == 422
    assert by_deal.status_code == 422


def test_activity_list_filters_by_deal(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-activity-deal")
    token = owner["access_token"]
    deal = _deal(client, token, _pipeline(client, token)["id"])
    client.post("/api/v1/activities", json={"kind": "call", "subject": "Pricing call", "deal_id": deal["id"]}, headers=_h(token))
    client.post("/api/v1/activities", json={"kind": "note", "subject": "Unrelated"}, headers=_h(token))

    body = client.get(f"/api/v1/activities?deal_id={deal['id']}", headers=_h(token)).json()

    assert body["total"] == 1
    assert body["items"][0]["subject"] == "Pricing call"


# ---- contact tools -----------------------------------------------------------------------

def test_archive_and_restore_for_a_missing_id_are_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-archive-missing")
    headers = _h(owner["access_token"])

    assert client.post(f"/api/v1/contacts/{uuid4()}/archive", headers=headers).status_code == 404
    assert client.post(f"/api/v1/contacts/{uuid4()}/restore", headers=headers).status_code == 404


def test_customer_360_for_a_missing_contact_is_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-360-missing")

    assert client.get(f"/api/v1/contacts/{uuid4()}/360", headers=_h(owner["access_token"])).status_code == 404


def test_customer_360_reports_no_company_once_it_is_deleted(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-360-company")
    token = owner["access_token"]
    company = client.post("/api/v1/companies", json={"name": "Gone Ltd"}, headers=_h(token)).json()
    contact = client.post(
        "/api/v1/contacts", json={"first_name": "Ada", "company_id": company["id"]}, headers=_h(token)
    ).json()
    client.delete(f"/api/v1/companies/{company['id']}", headers=_h(token))

    body = client.get(f"/api/v1/contacts/{contact['id']}/360", headers=_h(token)).json()

    assert body["company"] is None


def test_customer_360_lists_appointments_and_calls_for_the_contact_only(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-360-scope")
    token = owner["access_token"]
    ada = client.post("/api/v1/contacts", json={"first_name": "Ada"}, headers=_h(token)).json()
    grace = client.post("/api/v1/contacts", json={"first_name": "Grace"}, headers=_h(token)).json()
    seed.appointment(owner["tenant_id"], _uuid(grace["id"]))
    seed.call(owner["tenant_id"], contact_id=_uuid(ada["id"]))

    body = client.get(f"/api/v1/contacts/{ada['id']}/360", headers=_h(token)).json()

    assert body["appointments"] == []
    assert len(body["calls"]) == 1


def test_export_of_an_empty_workspace_is_only_the_header(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-export-empty")

    response = client.get("/api/v1/contacts/export.csv", headers=_h(owner["access_token"]))

    assert response.status_code == 200
    assert response.text == "first_name,last_name,email,phone,job_title,lead_status,tags,is_active,created_at\r\n"


def test_import_reuses_an_existing_company_by_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-import-company")
    token = owner["access_token"]
    company_id = seed.company(owner["tenant_id"], "Initech")
    header = "first_name,company\n"

    response = client.post(
        "/api/v1/contacts/import",
        json={"csv_text": header + "Ada,INITECH\nGrace,Initech\n", "dry_run": False},
        headers=_h(token),
    )

    assert response.json()["created"] == 2
    listed = client.get("/api/v1/contacts", headers=_h(token)).json()
    assert all(c["company_id"] == str(company_id) for c in listed["items"])
    companies = client.get("/api/v1/companies", headers=_h(token)).json()
    assert companies["total"] == 1


def test_import_creates_a_company_for_a_new_name_once(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-import-newcompany")
    token = owner["access_token"]

    client.post(
        "/api/v1/contacts/import",
        json={"csv_text": "first_name,company\nAda,Hooli\nGrace,hooli\n", "dry_run": False},
        headers=_h(token),
    )

    companies = client.get("/api/v1/companies", headers=_h(token)).json()
    assert companies["total"] == 1
    assert companies["items"][0]["name"] == "Hooli"


def test_duplicates_list_phone_groups_only_for_trimmed_matches(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-br-dups-phone")
    token = owner["access_token"]
    client.post("/api/v1/contacts", json={"first_name": "A", "phone": "+15550009"}, headers=_h(token))
    client.post("/api/v1/contacts", json={"first_name": "B", "phone": "+15550009"}, headers=_h(token))
    client.post("/api/v1/contacts", json={"first_name": "C", "phone": "+15550010"}, headers=_h(token))

    groups = client.get("/api/v1/contacts/duplicates", headers=_h(token)).json()["groups"]

    assert [(g["match"], g["value"], len(g["contacts"])) for g in groups] == [("phone", "+15550009", 2)]


def _uuid(value: str):
    from uuid import UUID

    return UUID(value)
