"""Contact archive and restore, CSV import and export, duplicates, and the Customer 360 view."""

import csv
import io
from datetime import timedelta
from uuid import UUID

from fastapi.testclient import TestClient

from app.models.models import AuditLog, Call, Company, Contact
from tests.support import Seed, rows, update_row, utc_now_naive


def _contact(client: TestClient, token: str, **fields) -> dict:
    response = client.post(
        "/api/v1/contacts",
        json={"first_name": "Ada", **fields},
        headers=Seed.headers(token),
    )
    assert response.status_code == 200, response.text
    return response.json()


def _import(client: TestClient, token: str, csv_text: str, dry_run: bool = False):
    return client.post(
        "/api/v1/contacts/import",
        json={"csv_text": csv_text, "dry_run": dry_run},
        headers=Seed.headers(token),
    )


# ---- archive and restore -------------------------------------------------------------------

def test_archived_contacts_are_hidden_from_the_active_list_and_can_be_restored(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-archive")
    token = owner["access_token"]
    kept = _contact(client, token, first_name="Kept")
    gone = _contact(client, token, first_name="Gone")

    archived = client.post(f"/api/v1/contacts/{gone['id']}/archive", headers=Seed.headers(token))
    active_only = client.get("/api/v1/contacts?archived=false", headers=Seed.headers(token)).json()
    archived_only = client.get("/api/v1/contacts?archived=true", headers=Seed.headers(token)).json()
    everything = client.get("/api/v1/contacts", headers=Seed.headers(token)).json()
    restored = client.post(f"/api/v1/contacts/{gone['id']}/restore", headers=Seed.headers(token))

    assert archived.status_code == 200
    assert archived.json()["is_active"] is False
    assert [c["id"] for c in active_only["items"]] == [kept["id"]]
    assert [c["id"] for c in archived_only["items"]] == [gone["id"]]
    assert everything["total"] == 2
    assert restored.json()["is_active"] is True


def test_viewer_cannot_archive_a_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-archive-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-archive-viewer"))
    contact = _contact(client, owner["access_token"])

    response = client.post(f"/api/v1/contacts/{contact['id']}/archive", headers=Seed.headers(viewer))

    assert response.status_code == 403


def test_archive_of_another_workspace_contact_is_404(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-archive-iso")
    globex = seed.owner("globex-archive-iso")
    contact = _contact(client, acme["access_token"])

    response = client.post(f"/api/v1/contacts/{contact['id']}/archive", headers=Seed.headers(globex["access_token"]))

    assert response.status_code == 404


# ---- contact fields added in Phase 3 -------------------------------------------------------

def test_custom_fields_and_company_can_be_set_on_a_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-contact-fields")
    token = owner["access_token"]
    company = seed.company(owner["tenant_id"], "Initech")
    contact = _contact(client, token)

    updated = client.put(
        f"/api/v1/contacts/{contact['id']}",
        json={"custom_fields": {"renewal": "2027"}, "company_id": str(company)},
        headers=Seed.headers(token),
    )

    assert updated.status_code == 200
    assert updated.json()["custom_fields"] == {"renewal": "2027"}
    assert updated.json()["company_id"] == str(company)


def test_contact_cannot_link_a_company_from_another_workspace(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-contact-company-iso")
    globex = seed.owner("globex-contact-company-iso")
    contact = _contact(client, acme["access_token"])
    foreign = seed.company(globex["tenant_id"], "Umbrella")

    response = client.put(
        f"/api/v1/contacts/{contact['id']}",
        json={"company_id": str(foreign)},
        headers=Seed.headers(acme["access_token"]),
    )

    assert response.status_code == 422


# ---- export --------------------------------------------------------------------------------

def test_export_returns_every_contact_as_csv_and_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-export")
    token = owner["access_token"]
    _contact(client, token, first_name="Ada", last_name="Lovelace", email="ada@example.com", tags=["vip"])

    response = client.get("/api/v1/contacts/export.csv", headers=Seed.headers(token))

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("text/csv")
    assert response.headers["cache-control"] == "no-store"
    reader = list(csv.DictReader(io.StringIO(response.text)))
    assert reader[0]["first_name"] == "Ada"
    assert reader[0]["email"] == "ada@example.com"
    audit = rows(AuditLog, AuditLog.action == "contacts.export")
    assert len(audit) == 1
    assert audit[0].changes == {"rows": 1}


def test_export_neutralises_spreadsheet_formulas(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-export-formula")
    token = owner["access_token"]
    _contact(client, token, first_name="=HYPERLINK(\"http://evil\")", job_title="+cmd", phone="-555")

    response = client.get("/api/v1/contacts/export.csv", headers=Seed.headers(token))

    row = next(csv.DictReader(io.StringIO(response.text)))
    assert row["first_name"] == "'=HYPERLINK(\"http://evil\")"
    assert row["job_title"] == "'+cmd"
    assert row["phone"] == "'-555"


def test_only_owners_and_managers_can_export(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-export-roles")
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-export-roles"))

    response = client.get("/api/v1/contacts/export.csv", headers=Seed.headers(receptionist))

    assert response.status_code == 403


# ---- import --------------------------------------------------------------------------------

CSV_HEADER = "first_name,last_name,email,phone,job_title,company,lead_status,tags\n"


def test_import_dry_run_reports_what_would_happen_and_writes_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-dry")
    token = owner["access_token"]
    text = CSV_HEADER + "Ada,Lovelace,ada@example.com,,,Analytical,qualified,vip;early\nGrace,,grace@example.com,,,,,\n"

    response = _import(client, token, text, dry_run=True)

    body = response.json()
    assert response.status_code == 200
    assert body == {"dry_run": True, "rows": 2, "created": 2, "skipped_duplicates": 0, "invalid": []}
    assert rows(Contact, Contact.tenant_id == owner["tenant_id"]) == []


def test_import_creates_contacts_companies_and_tags(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-write")
    token = owner["access_token"]
    text = CSV_HEADER + "Ada,Lovelace,Ada@Example.com,+15550001,Engineer,Analytical Engines,qualified,vip;early\nGrace,,,,,Analytical Engines,,\n"

    response = _import(client, token, text)

    assert response.json()["created"] == 2
    contacts = {c.first_name: c for c in rows(Contact, Contact.tenant_id == owner["tenant_id"])}
    assert contacts["Ada"].email == "ada@example.com"
    assert contacts["Ada"].tags == ["vip", "early"]
    assert contacts["Ada"].lead_status == "qualified"
    assert contacts["Ada"].company_id is not None
    assert contacts["Grace"].company_id == contacts["Ada"].company_id
    assert len(rows(Company, Company.tenant_id == owner["tenant_id"])) == 1


def test_import_skips_emails_that_already_exist_and_repeats_within_the_file(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-dup")
    token = owner["access_token"]
    _contact(client, token, first_name="Existing", email="ada@example.com")
    text = CSV_HEADER + "Ada,,ADA@example.com,,,,,\nNew,,new@example.com,,,,,\nNew Again,,new@example.com,,,,,\nNoEmail,,,,,,,\n"

    response = _import(client, token, text)

    body = response.json()
    assert body["skipped_duplicates"] == 2
    assert body["created"] == 2
    assert len(rows(Contact, Contact.tenant_id == owner["tenant_id"])) == 3


def test_import_reports_bad_rows_by_line_and_still_imports_the_good_ones(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-bad")
    token = owner["access_token"]
    text = (
        CSV_HEADER
        + ",NoName,,,,,,\n"
        + "Bad Mail,,not-an-email,,,,,\n"
        + "Bad Status,,,,,,imaginary,\n"
        + "Good,,good@example.com,,,,,\n"
        + "Long,,,,,,,"
        + ";".join(f"t{i}" for i in range(21))
        + "\n"
    )

    response = _import(client, token, text)

    body = response.json()
    assert body["created"] == 1
    assert [(e["line"], e["message"]) for e in body["invalid"]] == [
        (2, "first_name is required"),
        (3, "email is not a valid address"),
        (4, "lead_status must be one of new, contacted, qualified, unqualified, converted, junk"),
        (6, "tags allow at most 20 tags of 50 characters"),
    ]


def test_import_refuses_unknown_or_duplicate_columns_and_missing_first_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-headers")
    token = owner["access_token"]

    unknown = _import(client, token, "first_name,favourite_colour\nAda,blue\n")
    duplicate = _import(client, token, "first_name,email,Email\nAda,a@x.io,a@x.io\n")
    missing = _import(client, token, "last_name,email\nLovelace,a@x.io\n")
    empty = _import(client, token, "\n\n")

    assert unknown.status_code == 422
    assert "favourite_colour" in unknown.json()["detail"]
    assert duplicate.status_code == 422
    assert missing.status_code == 422
    assert "first_name" in missing.json()["detail"]
    assert empty.status_code == 422


def test_import_refuses_more_than_2000_rows(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-limit")
    text = "first_name\n" + "".join(f"Person{i}\n" for i in range(2001))

    response = _import(client, owner["access_token"], text)

    assert response.status_code == 422


def test_import_requires_a_write_role(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-import-viewer"))

    response = _import(client, viewer, CSV_HEADER + "Ada,,,,,,,\n")

    assert response.status_code == 403


def test_real_import_is_recorded_in_the_audit_log(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-audit")

    _import(client, owner["access_token"], CSV_HEADER + "Ada,,,,,,,\n")

    entries = rows(AuditLog, AuditLog.action == "contacts.import")
    assert len(entries) == 1
    assert entries[0].changes == {"created": 1, "skipped_duplicates": 0, "invalid": 0}


def test_dry_run_is_not_audited_as_an_import(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-import-audit-dry")

    _import(client, owner["access_token"], CSV_HEADER + "Ada,,,,,,,\n", dry_run=True)

    assert rows(AuditLog, AuditLog.action == "contacts.import") == []


# ---- duplicates ----------------------------------------------------------------------------

def test_duplicates_are_grouped_by_email_and_phone(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-dups")
    token = owner["access_token"]
    a = _contact(client, token, first_name="Ada", email="ada@example.com", phone="+1 555 0001")
    b = _contact(client, token, first_name="Ada L", email="ADA@example.com")
    c = _contact(client, token, first_name="Phone twin", phone="+1 555 0001")
    _contact(client, token, first_name="Unique", email="solo@example.com")

    body = client.get("/api/v1/contacts/duplicates", headers=Seed.headers(token)).json()

    groups = {(g["match"], g["value"]): {m["id"] for m in g["contacts"]} for g in body["groups"]}
    assert groups[("email", "ada@example.com")] == {a["id"], b["id"]}
    assert groups[("phone", "+1 555 0001")] == {a["id"], c["id"]}
    assert len(groups) == 2


def test_duplicates_are_empty_when_nothing_repeats(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-dups-none")
    _contact(client, owner["access_token"], email="one@example.com")

    body = client.get("/api/v1/contacts/duplicates", headers=Seed.headers(owner["access_token"])).json()

    assert body == {"groups": []}


def test_duplicates_never_cross_workspaces(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-dups-iso")
    globex = seed.owner("globex-dups-iso")
    _contact(client, acme["access_token"], email="shared@example.com")
    _contact(client, globex["access_token"], email="shared@example.com")

    body = client.get("/api/v1/contacts/duplicates", headers=Seed.headers(acme["access_token"])).json()

    assert body == {"groups": []}


# ---- Customer 360 --------------------------------------------------------------------------

def test_customer_360_gathers_the_whole_relationship_in_one_response(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-360")
    token = owner["access_token"]
    company = seed.company(owner["tenant_id"], "Hooli")
    contact = _contact(client, token, first_name="Ada", email="ada@example.com", company_id=str(company))
    pipeline = client.post("/api/v1/pipelines", json={"name": "Sales"}, headers=Seed.headers(token)).json()
    client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "Pro plan", "contact_id": contact["id"], "amount": "300"},
        headers=Seed.headers(token),
    )
    client.post(
        "/api/v1/tasks",
        json={"title": "Send proposal", "contact_id": contact["id"], "due_at": (utc_now_naive() + timedelta(days=1)).isoformat()},
        headers=Seed.headers(token),
    )
    client.post(
        "/api/v1/activities",
        json={"kind": "note", "subject": "Interested in SSO", "contact_id": contact["id"]},
        headers=Seed.headers(token),
    )
    seed.appointment(owner["tenant_id"], _uuid(contact["id"]))
    call_id = seed.call(owner["tenant_id"], contact_id=_uuid(contact["id"]))
    update_row(Call, call_id, summary="Asked about pricing")

    body = client.get(f"/api/v1/contacts/{contact['id']}/360", headers=Seed.headers(token)).json()

    assert body["contact"]["email"] == "ada@example.com"
    assert body["company"]["name"] == "Hooli"
    assert [d["title"] for d in body["deals"]] == ["Pro plan"]
    assert [t["title"] for t in body["open_tasks"]] == ["Send proposal"]
    assert body["activities"][0]["subject"] == "Interested in SSO"
    assert len(body["appointments"]) == 1
    assert body["calls"][0]["summary"] == "Asked about pricing"


def test_customer_360_omits_completed_tasks_and_missing_companies(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-360-empty")
    token = owner["access_token"]
    contact = _contact(client, token)
    task = client.post("/api/v1/tasks", json={"title": "Done", "contact_id": contact["id"]}, headers=Seed.headers(token)).json()
    client.post(f"/api/v1/tasks/{task['id']}/complete", headers=Seed.headers(token))

    body = client.get(f"/api/v1/contacts/{contact['id']}/360", headers=Seed.headers(token)).json()

    assert body["company"] is None
    assert body["open_tasks"] == []
    assert body["deals"] == []
    assert body["calls"] == []


def test_customer_360_for_another_workspace_is_404(client: TestClient, seed: Seed) -> None:
    acme = seed.owner("acme-360-iso")
    globex = seed.owner("globex-360-iso")
    contact = _contact(client, acme["access_token"])

    response = client.get(f"/api/v1/contacts/{contact['id']}/360", headers=Seed.headers(globex["access_token"]))

    assert response.status_code == 404


def _uuid(value: str) -> UUID:
    return UUID(value)

