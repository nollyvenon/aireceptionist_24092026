"""Provider connections API: listing, saving, live testing, disconnecting and the rules around them."""

from cryptography.fernet import Fernet
from fastapi.testclient import TestClient
from sqlalchemy import text

from app.schemas.providers import MAX_FIELD_NAME_LENGTH, MAX_FIELD_VALUE_LENGTH, MAX_FIELDS_PER_PROVIDER
from app.security.secret_box import SecretBox
from app.services import provider_checks
from app.services.provider_catalog import detect_mode
from app.services.provider_checks import CheckOutcome
from tests.support import Seed, sync_engine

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


def _stub_check(monkeypatch, ok: bool, message: str) -> list[tuple[str, dict]]:
    calls: list[tuple[str, dict]] = []

    async def fake(provider, credentials, transport=None):
        calls.append((provider, dict(credentials)))
        return CheckOutcome(ok=ok, message=message)

    monkeypatch.setattr(provider_checks, "check_provider", fake)
    return calls


def _audit_actions(tenant_id) -> list[str]:
    with sync_engine.connect() as connection:
        return [
            row.action
            for row in connection.execute(
                text(
                    "SELECT action FROM audit_logs WHERE tenant_id = CAST(:tenant AS uuid) ORDER BY created_at"
                ),
                {"tenant": str(tenant_id)},
            )
        ]


def _status_row(client: TestClient, headers: dict, provider: str) -> dict:
    items = client.get("/api/v1/providers", headers=headers).json()["items"]
    return next(item for item in items if item["provider"] == provider)


def test_the_provider_list_shows_every_provider_and_its_connection_state(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("cov-prov-list")
    headers = Seed.headers(owner["access_token"])
    assert _status_row(client, headers, "openai")["status"] == "not_connected"

    client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=headers)
    assert _status_row(client, headers, "openai")["status"] == "untested"
    assert _status_row(client, headers, "openai")["configured"] is True

    _stub_check(monkeypatch, ok=True, message="Key accepted")
    client.post("/api/v1/providers/openai/test", headers=headers)
    connected = _status_row(client, headers, "openai")
    assert connected["status"] == "connected"
    assert connected["last_test_ok"] is True
    assert connected["last_test_message"] == "Key accepted"
    assert connected["last_tested_at"] is not None
    assert all("value" not in field for field in connected["fields"])

    listing = client.get("/api/v1/providers", headers=headers).json()["items"]
    assert {item["provider"] for item in listing} >= {"openai", "twilio", "stripe"}


def test_a_team_member_without_configuration_rights_cannot_read_or_change_providers(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("cov-prov-rights")
    sales = Seed.headers(seed.login(seed.member(owner["tenant_id"], "sales", "cov-prov-rights")))

    assert client.get("/api/v1/providers", headers=sales).status_code == 403
    assert client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=sales).status_code == 403
    assert client.post("/api/v1/providers/openai/test", headers=sales).status_code == 403
    assert client.delete("/api/v1/providers/openai", headers=sales).status_code == 403


def test_an_unknown_provider_is_not_found_on_every_action(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-prov-unknown")
    headers = Seed.headers(owner["access_token"])

    saved = client.put("/api/v1/providers/carrier-pigeon", json={"credentials": {"a": "b"}}, headers=headers)
    tested = client.post("/api/v1/providers/carrier-pigeon/test", headers=headers)
    removed = client.delete("/api/v1/providers/carrier-pigeon", headers=headers)

    assert saved.status_code == 404
    assert tested.status_code == 404
    assert removed.status_code == 404
    assert saved.json()["detail"] == "Unknown provider"


def test_invalid_credentials_are_refused_with_the_problems_listed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-prov-invalid")
    headers = Seed.headers(owner["access_token"])

    response = client.put("/api/v1/providers/openai", json={"credentials": {"wrong": "x"}}, headers=headers)

    assert response.status_code == 422
    assert response.json()["detail"]
    assert _status_row(client, headers, "openai")["configured"] is False


def test_credentials_with_too_many_fields_or_oversized_values_are_rejected_by_the_schema(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("cov-prov-bounds")
    headers = Seed.headers(owner["access_token"])
    too_many = {f"field_{index}": "v" for index in range(MAX_FIELDS_PER_PROVIDER + 1)}
    too_long_value = {"api_key": "x" * (MAX_FIELD_VALUE_LENGTH + 1)}
    too_long_name = {"n" * (MAX_FIELD_NAME_LENGTH + 1): "v"}

    for credentials in (too_many, too_long_value, too_long_name):
        response = client.put("/api/v1/providers/openai", json={"credentials": credentials}, headers=headers)
        assert response.status_code == 422, credentials.keys()


def test_stripe_keys_record_whether_the_connection_is_live_or_test(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-prov-mode")
    headers = Seed.headers(owner["access_token"])

    test_mode = client.put("/api/v1/providers/stripe", json={"credentials": STRIPE_TEST}, headers=headers)
    assert test_mode.status_code == 200, test_mode.text
    assert test_mode.json()["mode"] == "test"

    live_mode = client.put("/api/v1/providers/stripe", json={"credentials": STRIPE_LIVE}, headers=headers)
    assert live_mode.json()["mode"] == "live"
    assert _status_row(client, headers, "openai")["mode"] is None


def test_a_mode_is_not_detected_for_stripe_keys_without_a_known_prefix() -> None:
    assert detect_mode("stripe", {"secret_key": "rk_live_unknown"}) is None
    assert detect_mode("stripe", {}) is None
    assert detect_mode("openai", {"api_key": "sk-x"}) is None


def test_saving_clears_the_previous_test_result_and_is_audited(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("cov-prov-save")
    headers = Seed.headers(owner["access_token"])
    client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=headers)
    _stub_check(monkeypatch, ok=False, message="Rejected")
    client.post("/api/v1/providers/openai/test", headers=headers)
    assert _status_row(client, headers, "openai")["status"] == "failed"

    replaced = client.put(
        "/api/v1/providers/openai", json={"credentials": {"api_key": "sk-" + "d" * 24}}, headers=headers
    )

    assert replaced.status_code == 200
    assert replaced.json()["status"] == "untested"
    assert replaced.json()["last_test_message"] is None
    assert "provider.credentials_saved" in _audit_actions(owner["tenant_id"])


def test_a_live_test_records_a_failure_and_truncates_long_messages(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("cov-prov-fail")
    headers = Seed.headers(owner["access_token"])
    client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=headers)
    calls = _stub_check(monkeypatch, ok=False, message="x" * 400)

    response = client.post("/api/v1/providers/openai/test", headers=headers)

    assert response.status_code == 200, response.text
    assert response.json()["status"] == "failed"
    assert len(response.json()["last_test_message"]) == 255
    assert calls == [("openai", OPENAI)]
    assert "provider.tested" in _audit_actions(owner["tenant_id"])


def test_a_test_needs_saved_credentials_first(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("cov-prov-untested")
    calls = _stub_check(monkeypatch, ok=True, message="never")

    response = client.post("/api/v1/providers/twilio/test", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 409
    assert response.json()["detail"] == "Connect this provider before testing it."
    assert calls == []


def test_credentials_that_cannot_be_decrypted_must_be_saved_again(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("cov-prov-undecryptable")
    headers = Seed.headers(owner["access_token"])
    client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=headers)
    foreign = SecretBox(Fernet.generate_key().decode()).seal(OPENAI)
    with sync_engine.begin() as connection:
        connection.execute(
            text(
                "UPDATE provider_connections SET encrypted_credentials = :token "
                "WHERE tenant_id = CAST(:tenant AS uuid) AND provider = 'openai'"
            ),
            {"token": foreign, "tenant": str(owner["tenant_id"])},
        )
    calls = _stub_check(monkeypatch, ok=True, message="never")

    response = client.post("/api/v1/providers/openai/test", headers=headers)

    assert response.status_code == 409
    assert response.json()["detail"] == "The saved credentials cannot be read. Save them again."
    assert calls == []


def test_disconnecting_removes_the_credentials_and_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-prov-disconnect")
    headers = Seed.headers(owner["access_token"])
    client.put("/api/v1/providers/openai", json={"credentials": OPENAI}, headers=headers)

    removed = client.delete("/api/v1/providers/openai", headers=headers)

    assert removed.status_code == 200
    assert removed.json() == {"status": "disconnected"}
    assert _status_row(client, headers, "openai")["status"] == "not_connected"
    assert "provider.disconnected" in _audit_actions(owner["tenant_id"])


def test_disconnecting_a_provider_that_is_not_connected_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-prov-disconnect-404")

    response = client.delete("/api/v1/providers/openai", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 404
    assert response.json()["detail"] == "Provider is not connected"
