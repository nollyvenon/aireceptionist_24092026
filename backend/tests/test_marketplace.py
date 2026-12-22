"""Marketplace API tests: catalog, install lifecycle, encrypted configuration and connection tests."""

from uuid import uuid4

import httpx
import pytest
from cryptography.fernet import Fernet
from fastapi.testclient import TestClient

from app.models.integration import Integration
from app.services import integration_connectivity
from app.services.integration_connectivity import check_stripe
from app.services.secret_box import (
    SecretBoxNotConfiguredError,
    SecretDecryptionError,
    decrypt_secret,
    encrypt_secret,
    mask_secret,
)

PLAINTEXT_KEY = "sk_test_123456789012"


@pytest.fixture(autouse=True)
def encryption_key(monkeypatch):
    key = Fernet.generate_key().decode("utf-8")
    monkeypatch.setenv("INTEGRATION_ENCRYPTION_KEY", key)
    return key


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


def _install_stripe(client: TestClient, token: str, api_key: str = PLAINTEXT_KEY) -> str:
    response = client.post(
        "/api/v1/marketplace/integrations/stripe/install",
        headers=_auth(token),
        json={"api_key": api_key},
    )
    assert response.status_code == 200, response.text
    return response.json()["integration_id"]


class FakeHttpResponse:
    def __init__(self, status_code):
        self.status_code = status_code


def _fake_stripe(monkeypatch, status_code=None, raise_exc=None):
    seen = {}

    def fake_get(url, headers=None, timeout=None):
        seen["url"] = url
        seen["headers"] = headers
        if raise_exc:
            raise raise_exc
        return FakeHttpResponse(status_code)

    monkeypatch.setattr(httpx, "get", fake_get)
    return seen


# --- Catalog -----------------------------------------------------------------

def test_list_integrations_returns_catalog(client: TestClient):
    response = client.get("/api/v1/marketplace/integrations")

    assert response.status_code == 200
    names = [i["name"] for i in response.json()["integrations"]]
    assert "stripe" in names
    assert "zapier" in names


def test_get_integration_details_reports_install_state(client: TestClient, test_token, test_organization):
    before = client.get("/api/v1/marketplace/integrations/stripe", headers=_auth(test_token))
    assert before.status_code == 200
    assert before.json()["installed"] is False
    assert before.json()["required_fields"] == ["api_key"]

    _install_stripe(client, test_token)
    after = client.get("/api/v1/marketplace/integrations/stripe", headers=_auth(test_token))
    assert after.json()["installed"] is True


def test_get_unknown_integration_returns_404(client: TestClient, test_token):
    response = client.get("/api/v1/marketplace/integrations/not-a-real-thing", headers=_auth(test_token))
    assert response.status_code == 404


def test_list_extensions_marks_installed_items(client: TestClient, test_token):
    _install_stripe(client, test_token)
    response = client.get("/api/v1/marketplace/extensions", headers=_auth(test_token))

    assert response.status_code == 200
    extensions = {e["name"]: e for e in response.json()["extensions"]}
    assert extensions["stripe"]["installed"] is True
    assert extensions["zapier"]["installed"] is False


# --- Install -----------------------------------------------------------------

def test_install_stores_secret_encrypted(client: TestClient, test_token, db, test_organization):
    integration_id = _install_stripe(client, test_token)

    row = db.query(Integration).filter(Integration.id == integration_id).one()
    stored_token = row.config["secrets"]["api_key"]
    assert PLAINTEXT_KEY not in str(row.config)
    assert decrypt_secret(stored_token) == PLAINTEXT_KEY
    assert row.is_active is True


def test_install_without_required_field_returns_422(client: TestClient, test_token):
    response = client.post("/api/v1/marketplace/integrations/stripe/install", headers=_auth(test_token), json={})
    assert response.status_code == 422
    assert "api_key" in response.json()["detail"]


def test_install_rejects_unknown_field(client: TestClient, test_token):
    response = client.post(
        "/api/v1/marketplace/integrations/stripe/install",
        headers=_auth(test_token),
        json={"api_key": PLAINTEXT_KEY, "bogus": "x"},
    )
    assert response.status_code == 422
    assert "bogus" in response.json()["detail"]


def test_install_unknown_integration_returns_404(client: TestClient, test_token):
    response = client.post(
        "/api/v1/marketplace/integrations/nope/install",
        headers=_auth(test_token),
        json={"api_key": "x"},
    )
    assert response.status_code == 404


def test_install_twice_returns_409(client: TestClient, test_token):
    _install_stripe(client, test_token)
    response = client.post(
        "/api/v1/marketplace/integrations/stripe/install",
        headers=_auth(test_token),
        json={"api_key": PLAINTEXT_KEY},
    )
    assert response.status_code == 409


def test_install_without_encryption_key_fails_loudly(client: TestClient, test_token, monkeypatch):
    monkeypatch.delenv("INTEGRATION_ENCRYPTION_KEY", raising=False)
    response = client.post(
        "/api/v1/marketplace/integrations/stripe/install",
        headers=_auth(test_token),
        json={"api_key": PLAINTEXT_KEY},
    )
    assert response.status_code == 503
    assert "INTEGRATION_ENCRYPTION_KEY" in response.json()["detail"]


# --- Installed list, configuration, uninstall --------------------------------

def test_installed_list_masks_secrets(client: TestClient, test_token):
    _install_stripe(client, test_token)
    response = client.get("/api/v1/marketplace/installed", headers=_auth(test_token))

    assert response.status_code == 200
    rows = response.json()
    assert len(rows) == 1
    assert rows[0]["name"] == "stripe"
    masked = rows[0]["config"]["secrets"]["api_key"]
    assert masked.endswith(PLAINTEXT_KEY[-4:])
    assert PLAINTEXT_KEY not in response.text


def test_get_configuration_returns_masked_settings(client: TestClient, test_token):
    integration_id = _install_stripe(client, test_token)
    response = client.get(f"/api/v1/marketplace/integrations/{integration_id}/config", headers=_auth(test_token))

    assert response.status_code == 200
    assert response.json()["config"]["secrets"]["api_key"].endswith(PLAINTEXT_KEY[-4:])
    assert PLAINTEXT_KEY not in response.text


def test_update_configuration_changes_secret_and_setting(client: TestClient, test_token, db):
    integration_id = _install_stripe(client, test_token)
    response = client.put(
        f"/api/v1/marketplace/integrations/{integration_id}/config",
        headers=_auth(test_token),
        json={"api_key": "sk_test_NEWKEY9999", "webhook_secret": "whsec_abc"},
    )

    assert response.status_code == 200
    row = db.query(Integration).filter(Integration.id == integration_id).one()
    assert decrypt_secret(row.config["secrets"]["api_key"]) == "sk_test_NEWKEY9999"
    assert decrypt_secret(row.config["secrets"]["webhook_secret"]) == "whsec_abc"
    assert "sk_test_NEWKEY9999" not in response.text


def test_update_configuration_clears_optional_secret(client: TestClient, test_token, db):
    integration_id = _install_stripe(client, test_token)
    client.put(
        f"/api/v1/marketplace/integrations/{integration_id}/config",
        headers=_auth(test_token),
        json={"webhook_secret": "whsec_abc"},
    )
    response = client.put(
        f"/api/v1/marketplace/integrations/{integration_id}/config",
        headers=_auth(test_token),
        json={"webhook_secret": None},
    )

    assert response.status_code == 200
    assert "webhook_secret" not in response.json()["config"]["secrets"]


def test_update_configuration_rejects_unknown_field(client: TestClient, test_token):
    integration_id = _install_stripe(client, test_token)
    response = client.put(
        f"/api/v1/marketplace/integrations/{integration_id}/config",
        headers=_auth(test_token),
        json={"not_a_field": "x"},
    )
    assert response.status_code == 422


def test_configuration_of_unknown_integration_returns_404(client: TestClient, test_token):
    response = client.get(f"/api/v1/marketplace/integrations/{uuid4()}/config", headers=_auth(test_token))
    assert response.status_code == 404


def test_uninstall_deactivates_and_keeps_record(client: TestClient, test_token, db):
    integration_id = _install_stripe(client, test_token)

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/uninstall", headers=_auth(test_token))

    assert response.status_code == 200
    assert response.json()["status"] == "uninstalled"
    row = db.query(Integration).filter(Integration.id == integration_id).one()
    assert row.is_active is False
    installed = client.get("/api/v1/marketplace/installed", headers=_auth(test_token)).json()
    assert installed == []


def test_uninstall_twice_returns_409(client: TestClient, test_token):
    integration_id = _install_stripe(client, test_token)
    client.post(f"/api/v1/marketplace/integrations/{integration_id}/uninstall", headers=_auth(test_token))

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/uninstall", headers=_auth(test_token))
    assert response.status_code == 409


def test_uninstall_unknown_integration_returns_404(client: TestClient, test_token):
    response = client.post(f"/api/v1/marketplace/integrations/{uuid4()}/uninstall", headers=_auth(test_token))
    assert response.status_code == 404


# --- Connection test ---------------------------------------------------------

def test_connection_test_succeeds_with_valid_stripe_key(client: TestClient, test_token, monkeypatch):
    seen = _fake_stripe(monkeypatch, status_code=200)
    integration_id = _install_stripe(client, test_token)

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/test", headers=_auth(test_token))

    assert response.status_code == 200
    assert response.json()["connected"] is True
    assert seen["url"] == integration_connectivity.STRIPE_BALANCE_URL
    assert seen["headers"] == {"Authorization": f"Bearer {PLAINTEXT_KEY}"}


def test_connection_test_reports_rejected_key(client: TestClient, test_token, monkeypatch):
    _fake_stripe(monkeypatch, status_code=401)
    integration_id = _install_stripe(client, test_token)

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/test", headers=_auth(test_token))

    assert response.status_code == 200
    assert response.json()["connected"] is False
    assert "rejected" in response.json()["detail"]


def test_connection_test_network_failure_returns_502(client: TestClient, test_token, monkeypatch):
    _fake_stripe(monkeypatch, raise_exc=httpx.ConnectError("boom"))
    integration_id = _install_stripe(client, test_token)

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/test", headers=_auth(test_token))

    assert response.status_code == 502
    assert "Could not reach Stripe" in response.json()["detail"]


def test_connection_test_unexpected_provider_status_returns_502(client: TestClient, test_token, monkeypatch):
    _fake_stripe(monkeypatch, status_code=500)
    integration_id = _install_stripe(client, test_token)

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/test", headers=_auth(test_token))
    assert response.status_code == 502


def test_connection_test_unavailable_for_other_integrations(client: TestClient, test_token, db, test_organization):
    integration = Integration(
        id=uuid4(),
        organization_id=test_organization.id,
        name="zapier",
        config={"settings": {}, "secrets": {"api_key": encrypt_secret("zk")}},
        is_active=True,
    )
    db.add(integration)
    db.commit()

    response = client.post(f"/api/v1/marketplace/integrations/{integration.id}/test", headers=_auth(test_token))
    assert response.status_code == 400
    assert "not available for zapier" in response.json()["detail"]


def test_connection_test_requires_installed_integration(client: TestClient, test_token):
    integration_id = _install_stripe(client, test_token)
    client.post(f"/api/v1/marketplace/integrations/{integration_id}/uninstall", headers=_auth(test_token))

    response = client.post(f"/api/v1/marketplace/integrations/{integration_id}/test", headers=_auth(test_token))
    assert response.status_code == 409


# --- Unit tests for the helpers ----------------------------------------------

def test_check_stripe_maps_statuses(monkeypatch):
    _fake_stripe(monkeypatch, status_code=200)
    assert check_stripe("sk") == (True, "Stripe accepted the API key")
    _fake_stripe(monkeypatch, status_code=401)
    assert check_stripe("sk") == (False, "Stripe rejected the API key")


def test_secret_box_round_trip_and_errors(monkeypatch):
    token = encrypt_secret("value")
    assert decrypt_secret(token) == "value"

    with pytest.raises(SecretDecryptionError):
        decrypt_secret("not-a-token")

    monkeypatch.setenv("INTEGRATION_ENCRYPTION_KEY", "not-a-fernet-key")
    with pytest.raises(SecretBoxNotConfiguredError):
        encrypt_secret("value")


def test_mask_secret_reveals_only_last_four():
    assert mask_secret("abcdefgh") == "****efgh"
    assert mask_secret("abc") == "****"
