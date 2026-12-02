"""Receptionist settings and contact consent: validation, roles, tenant isolation and audit trails."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import AuditLog
from tests.support import Seed, rows, save_receptionist


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def _record(client: TestClient, owner: dict, contact_id, channel: str, status: str, source: str):
    return client.post(
        f"/api/v1/contacts/{contact_id}/consent",
        json={"channel": channel, "status": status, "source": source},
        headers=_headers(owner),
    )


# --- receptionist settings ----------------------------------------------------


def test_receptionist_settings_have_safe_defaults_until_saved(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-settings-default")

    response = client.get("/api/v1/receptionist/settings", headers=_headers(owner))

    assert response.status_code == 200
    body = response.json()
    assert body["business_hours"]["enabled"] is False
    assert body["recording_retention_days"] == 90
    assert body["max_turns"] == 12


def test_saved_settings_are_returned_and_the_change_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-settings-save")

    saved = save_receptionist(client, owner, recording_retention_days=30, max_concurrent_calls=3)

    assert saved["recording_retention_days"] == 30
    fetched = client.get("/api/v1/receptionist/settings", headers=_headers(owner)).json()
    assert fetched["max_concurrent_calls"] == 3
    (entry,) = rows(AuditLog, AuditLog.action == "receptionist.settings.update")
    assert entry.changes["before"]["recording_retention_days"] == 90
    assert entry.changes["after"]["recording_retention_days"] == 30


def test_invalid_business_hours_are_refused_and_nothing_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-settings-bad")
    current = client.get("/api/v1/receptionist/settings", headers=_headers(owner)).json()
    overlapping = {
        **current,
        "business_hours": {
            "enabled": True,
            "timezone": "UTC",
            "windows": {"mon": [{"start": "09:00", "end": "12:00"}, {"start": "11:00", "end": "13:00"}]},
        },
    }

    response = client.put("/api/v1/receptionist/settings", json=overlapping, headers=_headers(owner))

    assert response.status_code == 422
    assert rows(AuditLog, AuditLog.action == "receptionist.settings.update") == []


def test_managers_can_change_settings_and_receptionists_cannot(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-settings-roles")
    manager = seed.login(seed.member(owner["tenant_id"], "manager", "acme-settings-roles"))
    receptionist = seed.login(seed.member(owner["tenant_id"], "receptionist", "acme-settings-roles"))
    body = client.get("/api/v1/receptionist/settings", headers=_headers(owner)).json()

    allowed = client.put("/api/v1/receptionist/settings", json=body, headers=Seed.headers(manager))
    refused = client.put("/api/v1/receptionist/settings", json=body, headers=Seed.headers(receptionist))

    assert allowed.status_code == 200
    assert refused.status_code == 403


def test_every_member_can_read_the_settings(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-settings-read")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-settings-read"))

    response = client.get("/api/v1/receptionist/settings", headers=Seed.headers(viewer))

    assert response.status_code == 200


# --- contact consent -----------------------------------------------------------


def test_consent_history_is_kept_and_the_latest_decision_is_current(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-consent")
    contact_id = seed.contact(owner["tenant_id"], "Ada")
    assert _record(client, owner, contact_id, "voice", "granted", "web form").status_code == 201
    assert _record(client, owner, contact_id, "voice", "revoked", "phone call").status_code == 201

    body = client.get(f"/api/v1/contacts/{contact_id}/consent", headers=_headers(owner)).json()

    assert body["current"]["voice"] == "revoked"
    assert body["current"]["sms"] is None
    assert [item["status"] for item in body["history"]] == ["revoked", "granted"]
    assert len(rows(AuditLog, AuditLog.action == "contact.consent.record")) == 2


def test_consent_rejects_channels_that_do_not_exist(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-consent-channel")
    contact_id = seed.contact(owner["tenant_id"])

    response = _record(client, owner, contact_id, "fax", "granted", "form")

    assert response.status_code == 422


def test_consent_for_an_unknown_or_foreign_contact_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-consent-scope")
    foreign = seed.owner("acme-consent-other")
    foreign_contact = seed.contact(foreign["tenant_id"], "Grace")

    for contact_id in (foreign_contact, uuid4()):
        read = client.get(f"/api/v1/contacts/{contact_id}/consent", headers=_headers(owner))
        write = _record(client, owner, contact_id, "voice", "granted", "form")
        assert read.status_code == 404
        assert write.status_code == 404
        assert read.json()["detail"] == "Contact not found"


def test_viewers_can_read_consent_but_not_record_it(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-consent-viewer")
    contact_id = seed.contact(owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-consent-viewer"))

    read = client.get(f"/api/v1/contacts/{contact_id}/consent", headers=Seed.headers(viewer))
    write = client.post(
        f"/api/v1/contacts/{contact_id}/consent",
        json={"channel": "voice", "status": "granted", "source": "form"},
        headers=Seed.headers(viewer),
    )

    assert read.status_code == 200
    assert write.status_code == 403
