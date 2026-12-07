"""Provider connections are workspace-scoped, encrypted at rest, role-gated and audited."""

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.security.secret_box import SecretBox
from app.services import provider_checks
from app.services.provider_checks import CheckOutcome
from tests.support import Seed, sync_engine

SID = "AC" + "a" * 32
TWILIO = {"account_sid": SID, "auth_token": "b" * 32}
OPENAI = {"api_key": "sk-" + "c" * 24}
STRIPE_TEST = {
    "secret_key": "sk_test_" + "e" * 24,
    "publishable_key": "pk_test_" + "f" * 24,
    "webhook_secret": "whsec_" + "g" * 24,
}
STRIPE_LIVE = {
    "secret_key": "sk_live_" + "e" * 24,
    "publishable_key": "pk_live_" + "f" * 24,
    "webhook_secret": "whsec_" + "g" * 24,
}


def _fake_check(ok: bool, message: str):
    async def fake(provider, credentials, transport=None):
        return CheckOutcome(ok=ok, message=message)

    return fake


def _save(client: TestClient, headers: dict, provider: str, credentials: dict):
    return client.put(f"/api/v1/providers/{provider}", json={"credentials": credentials}, headers=headers)


def _audit(tenant_id: str) -> list:
    with sync_engine.connect() as connection:
        rows = connection.execute(
            text(
                "SELECT action, changes FROM audit_logs "
                "WHERE tenant_id = CAST(:tenant AS uuid) ORDER BY created_at"
            ),
            {"tenant": tenant_id},
        )
        return [(row.action, row.changes) for row in rows]


def _stored_ciphertext(tenant_id: str, provider: str) -> str:
    with sync_engine.connect() as connection:
        return connection.execute(
            text(
                "SELECT encrypted_credentials FROM provider_connections "
                "WHERE tenant_id = CAST(:tenant AS uuid) AND provider = :provider"
            ),
            {"tenant": tenant_id, "provider": provider},
        ).scalar_one()


def test_listing_shows_every_provider_as_not_connected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-list")

    response = client.get("/api/v1/providers", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200
    items = response.json()["items"]
    assert [item["provider"] for item in items] == ["twilio", "openai", "elevenlabs", "stripe"]
    assert all(item["status"] == "not_connected" for item in items)


def test_saving_stores_secrets_encrypted_and_never_returns_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-save")
    headers = Seed.headers(owner["access_token"])

    response = _save(client, headers, "twilio", TWILIO)

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "untested"
    assert body["configured"] is True
    assert body["fields"][1]["secret"] is True
    assert TWILIO["auth_token"] not in response.text
    stored = _stored_ciphertext(owner["tenant_id"], "twilio")
    assert TWILIO["auth_token"] not in stored
    assert SecretBox(_current_provider_key()).open(stored) == TWILIO


def _current_provider_key() -> str:
    import os

    return os.environ["PROVIDER_ENCRYPTION_KEY"]


def test_invalid_credentials_are_rejected_with_every_problem_listed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-invalid")

    response = _save(client, Seed.headers(owner["access_token"]), "openai", {"api_key": "nope"})

    assert response.status_code == 422
    assert any("API key" in problem for problem in response.json()["detail"])


def test_unknown_providers_return_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-unknown")
    headers = Seed.headers(owner["access_token"])

    assert _save(client, headers, "sendgrid", {"api_key": "x"}).status_code == 404
    assert client.post("/api/v1/providers/sendgrid/test", headers=headers).status_code == 404
    assert client.delete("/api/v1/providers/sendgrid", headers=headers).status_code == 404


def test_only_configuration_roles_can_read_or_change_providers(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-roles")
    receptionist = Seed.headers(seed.login(seed.member(owner["tenant_id"], "receptionist", "front-desk")))
    manager = Seed.headers(seed.login(seed.member(owner["tenant_id"], "manager", "ops-lead")))

    assert client.get("/api/v1/providers", headers=receptionist).status_code == 403
    assert _save(client, receptionist, "openai", OPENAI).status_code == 403
    assert client.post("/api/v1/providers/openai/test", headers=receptionist).status_code == 403
    assert client.delete("/api/v1/providers/openai", headers=receptionist).status_code == 403
    assert client.get("/api/v1/providers", headers=manager).status_code == 200


def test_a_passing_test_marks_the_provider_connected_and_is_audited(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-pass")
    headers = Seed.headers(owner["access_token"])
    _save(client, headers, "twilio", TWILIO)
    monkeypatch.setattr(provider_checks, "check_provider", _fake_check(True, "Connected to Twilio."))

    response = client.post("/api/v1/providers/twilio/test", headers=headers)

    assert response.status_code == 200
    assert response.json()["status"] == "connected"
    assert response.json()["last_test_message"] == "Connected to Twilio."
    actions = _audit(owner["tenant_id"])
    assert [action for action, _ in actions] == ["provider.credentials_saved", "provider.tested"]
    assert actions[1][1] == {"provider": "twilio", "ok": True}


def test_a_failing_test_marks_the_provider_failed(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-fail")
    headers = Seed.headers(owner["access_token"])
    _save(client, headers, "openai", OPENAI)
    monkeypatch.setattr(provider_checks, "check_provider", _fake_check(False, "OpenAI rejected these credentials."))

    response = client.post("/api/v1/providers/openai/test", headers=headers)

    assert response.json()["status"] == "failed"
    assert response.json()["last_test_ok"] is False


def test_testing_before_saving_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-untested")

    response = client.post("/api/v1/providers/openai/test", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 409
    assert response.json()["detail"] == "Connect this provider before testing it."


def test_saving_again_clears_the_previous_test_result(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-resave")
    headers = Seed.headers(owner["access_token"])
    _save(client, headers, "openai", OPENAI)
    monkeypatch.setattr(provider_checks, "check_provider", _fake_check(True, "Connected to OpenAI."))
    client.post("/api/v1/providers/openai/test", headers=headers)

    response = _save(client, headers, "openai", {"api_key": "sk-" + "9" * 24})

    assert response.json()["status"] == "untested"
    assert response.json()["last_tested_at"] is None


def test_disconnecting_removes_the_credentials_and_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-disconnect")
    headers = Seed.headers(owner["access_token"])
    _save(client, headers, "openai", OPENAI)

    response = client.delete("/api/v1/providers/openai", headers=headers)

    assert response.status_code == 200
    assert response.json() == {"status": "disconnected"}
    status = next(item for item in client.get("/api/v1/providers", headers=headers).json()["items"] if item["provider"] == "openai")
    assert status["status"] == "not_connected"
    assert _audit(owner["tenant_id"])[-1][0] == "provider.disconnected"
    assert client.delete("/api/v1/providers/openai", headers=headers).status_code == 404


def test_a_workspace_cannot_see_or_test_another_workspaces_connection(client: TestClient, seed: Seed) -> None:
    first = seed.owner("acme-scope")
    second = seed.owner("globex-scope")
    _save(client, Seed.headers(first["access_token"]), "openai", OPENAI)

    listing = client.get("/api/v1/providers", headers=Seed.headers(second["access_token"])).json()["items"]
    test_attempt = client.post("/api/v1/providers/openai/test", headers=Seed.headers(second["access_token"]))

    assert all(item["status"] == "not_connected" for item in listing)
    assert test_attempt.status_code == 409


def test_audit_entries_record_field_names_but_never_values(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-audit")

    _save(client, Seed.headers(owner["access_token"]), "twilio", TWILIO)

    action, changes = _audit(owner["tenant_id"])[0]
    assert action == "provider.credentials_saved"
    assert changes == {"provider": "twilio", "fields": ["account_sid", "auth_token"]}
    assert TWILIO["auth_token"] not in str(changes)


def test_stripe_status_reports_test_or_live_mode(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-stripe")
    headers = Seed.headers(owner["access_token"])

    assert _save(client, headers, "stripe", STRIPE_TEST).json()["mode"] == "test"
    assert _save(client, headers, "stripe", STRIPE_LIVE).json()["mode"] == "live"


def test_credentials_sealed_with_another_key_are_reported_for_resaving(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-rotated")
    headers = Seed.headers(owner["access_token"])
    _save(client, headers, "openai", OPENAI)
    foreign_token = SecretBox(Fernet.generate_key().decode()).seal(OPENAI)
    with sync_engine.begin() as connection:
        connection.execute(
            text("UPDATE provider_connections SET encrypted_credentials = :token WHERE provider = 'openai'"),
            {"token": foreign_token},
        )

    response = client.post("/api/v1/providers/openai/test", headers=headers)

    assert response.status_code == 409
    assert response.json()["detail"] == "The saved credentials cannot be read. Save them again."
