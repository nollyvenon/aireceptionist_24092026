"""Workspace profile: reads for every member, owner and manager edits, validation, and audit trail."""

from fastapi.testclient import TestClient

from app.models.models import AuditLog
from tests.support import Seed, rows


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def _update_body(**overrides) -> dict:
    body = {
        "name": "Acme Dental",
        "email": "front-desk@acme-dental.example.com",
        "phone": "+15551234567",
        "timezone": "America/New_York",
    }
    body.update(overrides)
    return body


def test_workspace_profile_is_readable_by_members(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-read")

    response = client.get("/api/v1/workspace", headers=_headers(owner))

    assert response.status_code == 200
    body = response.json()
    assert body["email"] == "owner@acme-workspace-read.example.com"
    assert body["timezone"] == "UTC"


def test_owner_update_is_saved_returned_and_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-save")
    before = client.get("/api/v1/workspace", headers=_headers(owner)).json()

    response = client.patch("/api/v1/workspace", json=_update_body(), headers=_headers(owner))

    assert response.status_code == 200
    assert response.json()["name"] == "Acme Dental"
    fetched = client.get("/api/v1/workspace", headers=_headers(owner)).json()
    assert fetched["timezone"] == "America/New_York"
    assert fetched["phone"] == "+15551234567"
    (entry,) = rows(AuditLog, AuditLog.action == "workspace.update")
    assert entry.changes["before"]["name"] == before["name"]
    assert entry.changes["after"]["name"] == "Acme Dental"


def test_blank_phone_is_stored_as_none_and_name_is_trimmed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-blank")

    response = client.patch(
        "/api/v1/workspace",
        json=_update_body(name="  Acme  ", phone="   "),
        headers=_headers(owner),
    )

    assert response.status_code == 200
    assert response.json()["name"] == "Acme"
    assert response.json()["phone"] is None


def test_keeping_the_current_workspace_email_is_allowed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-same")

    response = client.patch(
        "/api/v1/workspace",
        json=_update_body(email="owner@acme-workspace-same.example.com"),
        headers=_headers(owner),
    )

    assert response.status_code == 200


def test_email_used_by_another_workspace_is_refused_and_nothing_is_audited(
    client: TestClient, seed: Seed
) -> None:
    seed.owner("acme-workspace-other")
    owner = seed.owner("acme-workspace-clash")

    response = client.patch(
        "/api/v1/workspace",
        json=_update_body(email="owner@acme-workspace-other.example.com"),
        headers=_headers(owner),
    )

    assert response.status_code == 400
    assert response.json()["detail"] == "That email is already used by another workspace"
    assert rows(AuditLog, AuditLog.action == "workspace.update") == []


def test_unknown_timezone_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-tz")

    response = client.patch(
        "/api/v1/workspace",
        json=_update_body(timezone="Mars/Olympus_Mons"),
        headers=_headers(owner),
    )

    assert response.status_code == 422
    assert rows(AuditLog, AuditLog.action == "workspace.update") == []


def test_blank_company_name_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-name")

    response = client.patch("/api/v1/workspace", json=_update_body(name="   "), headers=_headers(owner))

    assert response.status_code == 422


def test_managers_can_edit_and_receptionists_and_viewers_cannot(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-roles")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-workspace-roles"))
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-workspace-roles"))
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-workspace-roles"))

    allowed = client.patch("/api/v1/workspace", json=_update_body(), headers=Seed.headers(manager))
    refused = client.patch("/api/v1/workspace", json=_update_body(), headers=Seed.headers(receptionist))
    read_only = client.patch("/api/v1/workspace", json=_update_body(), headers=Seed.headers(viewer))

    assert allowed.status_code == 200
    assert refused.status_code == 403
    assert read_only.status_code == 403


def test_viewers_can_read_the_profile(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-workspace-viewread")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-workspace-viewread"))

    response = client.get("/api/v1/workspace", headers=Seed.headers(viewer))

    assert response.status_code == 200


def test_unauthenticated_requests_are_refused(client: TestClient) -> None:
    assert client.get("/api/v1/workspace").status_code == 401
    assert client.patch("/api/v1/workspace", json=_update_body()).status_code == 401
