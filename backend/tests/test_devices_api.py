"""Push device registration: a user registers, lists and removes only their own devices, and sends test pushes."""

import json
from urllib.parse import parse_qs

import httpx
import jwt
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Device
from app.services import push
from tests.support import Seed, rows

DEVICES = "/api/v1/devices"
TEST_PATH = "/api/v1/devices/test"
FCM_PROJECT = "voicedesk-test"
TOKEN_URI = "https://oauth2.googleapis.com/token"


@pytest.fixture(scope="module")
def signing_key() -> rsa.RSAPrivateKey:
    return rsa.generate_private_key(public_exponent=65537, key_size=2048)


@pytest.fixture
def service_account_file(tmp_path, signing_key):
    private_pem = signing_key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()
    path = tmp_path / "service-account.json"
    path.write_text(
        json.dumps(
            {
                "client_email": "push@voicedesk-test.iam.gserviceaccount.com",
                "private_key": private_pem,
                "token_uri": TOKEN_URI,
            }
        ),
        encoding="utf-8",
    )
    return path


@pytest.fixture
def fcm_configured(monkeypatch, service_account_file):
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", FCM_PROJECT)
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", str(service_account_file))


class FakeGoogle:
    """Stands in for Google's token service and FCM. Records what it was asked and can be told to refuse."""

    def __init__(self, *, token_status: int = 200, send_replies: list | None = None) -> None:
        self.token_status = token_status
        self.send_replies = list(send_replies or [])
        self.token_requests = 0
        self.assertions: list[str] = []
        self.sent: list[dict] = []

    def handler(self, request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            self.token_requests += 1
            form = parse_qs(request.content.decode())
            assert form["grant_type"] == ["urn:ietf:params:oauth:grant-type:jwt-bearer"]
            self.assertions.append(form["assertion"][0])
            if self.token_status != 200:
                return httpx.Response(self.token_status, json={"error": "invalid_grant"})
            return httpx.Response(200, json={"access_token": "ya29.test", "expires_in": 3599})
        if request.url.host == "fcm.googleapis.com":
            self.sent.append(
                {"authorization": request.headers["authorization"], "body": json.loads(request.content)}
            )
            status, body = self.send_replies.pop(0) if self.send_replies else (200, {"name": "messages/1"})
            return httpx.Response(status, json=body)
        return httpx.Response(404)


@pytest.fixture
def google(monkeypatch) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))
    return fake


def _register(client: TestClient, token: str, push_token: str, platform: str = "android") -> dict:
    response = client.post(
        DEVICES,
        json={"push_token": push_token, "platform": platform},
        headers=Seed.headers(token),
    )
    assert response.status_code in (200, 201), response.text
    return response.json()


def test_a_device_registers_and_the_token_is_never_returned_or_stored_in_clear(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-create")

    response = client.post(
        DEVICES,
        json={"push_token": "fcm-token-alpha", "platform": "android"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 201
    body = response.json()
    assert set(body) == {"id", "platform", "created_at", "last_seen_at"}
    assert body["platform"] == "android"
    assert "fcm-token-alpha" not in response.text
    stored = rows(Device, Device.user_id == owner["user_id"])
    assert len(stored) == 1
    assert stored[0].sealed_token != "fcm-token-alpha"
    assert stored[0].token_hash == push.hash_push_token("fcm-token-alpha")
    assert push.get_secret_box().open(stored[0].sealed_token) == {"push_token": "fcm-token-alpha"}


def test_registering_the_same_token_again_updates_the_row_and_creates_no_duplicate(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-again")
    first = _register(client, owner["access_token"], "fcm-token-beta")

    response = client.post(
        DEVICES,
        json={"push_token": "fcm-token-beta", "platform": "ios"},
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 200
    assert response.json()["id"] == first["id"]
    assert response.json()["platform"] == "ios"
    assert len(rows(Device)) == 1


def test_a_token_registered_by_another_account_moves_to_the_new_user(client: TestClient, seed: Seed) -> None:
    first_owner = seed.owner("acme-devices-hand")
    second_owner = seed.owner("globex-devices-hand")
    _register(client, first_owner["access_token"], "fcm-token-shared")

    _register(client, second_owner["access_token"], "fcm-token-shared")

    stored = rows(Device)
    assert len(stored) == 1
    assert stored[0].user_id == second_owner["user_id"]
    assert stored[0].tenant_id == second_owner["tenant_id"]


@pytest.mark.parametrize(
    "payload",
    [
        {"platform": "android"},
        {"push_token": "fcm-token-x", "platform": "web"},
        {"push_token": "   ", "platform": "ios"},
    ],
)
def test_invalid_registration_input_is_refused(client: TestClient, seed: Seed, payload: dict) -> None:
    owner = seed.owner("acme-devices-invalid")

    response = client.post(DEVICES, json=payload, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 422
    assert rows(Device) == []


def test_device_endpoints_require_a_signed_in_user(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-anon")
    device = _register(client, owner["access_token"], "fcm-token-anon")

    assert client.post(DEVICES, json={"push_token": "t", "platform": "ios"}).status_code == 401
    assert client.delete(f"{DEVICES}/{device['id']}").status_code == 401
    assert client.post(TEST_PATH).status_code == 401


def test_a_user_removes_their_own_device(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-remove")
    device = _register(client, owner["access_token"], "fcm-token-remove")

    response = client.delete(f"{DEVICES}/{device['id']}", headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 204
    assert rows(Device) == []


def test_a_user_cannot_remove_another_accounts_device(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-own")
    other = seed.owner("globex-devices-other")
    device = _register(client, owner["access_token"], "fcm-token-theirs")

    response = client.delete(f"{DEVICES}/{device['id']}", headers=Seed.headers(other["access_token"]))

    assert response.status_code == 404
    assert len(rows(Device)) == 1


def test_removing_an_unknown_device_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-devices-unknown")

    response = client.delete(
        f"{DEVICES}/00000000-0000-4000-8000-000000000000",
        headers=Seed.headers(owner["access_token"]),
    )

    assert response.status_code == 404
    assert response.json()["detail"] == "Device not found"


def test_a_test_push_is_refused_when_the_server_has_no_firebase_credentials(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-push-off")
    _register(client, owner["access_token"], "fcm-token-off")

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 503
    assert response.json()["detail"] == "Push notifications are not configured on this server."


def test_a_test_push_reaches_every_device_the_user_has(
    client: TestClient, seed: Seed, fcm_configured, google: FakeGoogle
) -> None:
    owner = seed.owner("acme-push-on")
    _register(client, owner["access_token"], "fcm-token-one")
    _register(client, owner["access_token"], "fcm-token-two", platform="ios")

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200
    assert response.json() == {"delivered": 2, "removed": 0, "failed": 0}
    assert google.token_requests == 1
    assert {entry["body"]["message"]["token"] for entry in google.sent} == {"fcm-token-one", "fcm-token-two"}
    first = google.sent[0]
    assert first["authorization"] == "Bearer ya29.test"
    assert first["body"]["message"]["notification"] == {
        "title": "VoiceDesk AI",
        "body": "Push notifications are working on this device.",
    }
    assert first["body"]["message"]["data"] == {"type": "test"}


def test_the_assertion_sent_to_google_is_signed_with_the_service_account_key(
    client: TestClient, seed: Seed, fcm_configured, google: FakeGoogle, signing_key
) -> None:
    owner = seed.owner("acme-push-jwt")
    _register(client, owner["access_token"], "fcm-token-jwt")

    client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assertion = google.assertions[-1]
    claims = jwt.decode(
        assertion,
        signing_key.public_key(),
        algorithms=["RS256"],
        audience=TOKEN_URI,
    )
    assert claims["iss"] == "push@voicedesk-test.iam.gserviceaccount.com"
    assert claims["scope"] == "https://www.googleapis.com/auth/firebase.messaging"
    assert claims["exp"] - claims["iat"] == 3600


def test_a_device_google_no_longer_accepts_is_removed_after_the_push(
    client: TestClient, seed: Seed, fcm_configured, monkeypatch
) -> None:
    owner = seed.owner("acme-push-gone")
    _register(client, owner["access_token"], "fcm-token-gone")
    unregistered = {
        "error": {
            "status": "NOT_FOUND",
            "message": "Requested entity was not found.",
            "details": [{"errorCode": "UNREGISTERED"}],
        }
    }
    fake = FakeGoogle(send_replies=[(404, unregistered)])
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200
    assert response.json() == {"delivered": 0, "removed": 1, "failed": 0}
    assert rows(Device) == []


def test_a_push_that_google_refuses_for_another_reason_keeps_the_device(
    client: TestClient, seed: Seed, fcm_configured, monkeypatch
) -> None:
    owner = seed.owner("acme-push-refused")
    _register(client, owner["access_token"], "fcm-token-refused")
    fake = FakeGoogle(send_replies=[(500, {"error": {"status": "INTERNAL"}})])
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.json() == {"delivered": 0, "removed": 0, "failed": 1}
    assert len(rows(Device)) == 1


def test_a_test_push_answers_503_when_Google_refuses_the_server_credentials(
    client: TestClient, seed: Seed, fcm_configured, monkeypatch
) -> None:
    owner = seed.owner("acme-push-token")
    _register(client, owner["access_token"], "fcm-token-creds")
    fake = FakeGoogle(token_status=401)
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 503
    assert response.json()["detail"] == "The push service is unavailable. Try again shortly."


def test_a_test_push_answers_503_when_the_service_account_file_is_unreadable(
    client: TestClient, seed: Seed, monkeypatch, tmp_path
) -> None:
    owner = seed.owner("acme-push-badfile")
    _register(client, owner["access_token"], "fcm-token-badfile")
    broken = tmp_path / "broken.json"
    broken.write_text("{not json", encoding="utf-8")
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", FCM_PROJECT)
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", str(broken))

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 503
    assert response.json()["detail"] == "Push notifications are not configured on this server."


def test_a_test_push_with_no_devices_sends_nothing(
    client: TestClient, seed: Seed, fcm_configured, google: FakeGoogle
) -> None:
    owner = seed.owner("acme-push-empty")

    response = client.post(TEST_PATH, headers=Seed.headers(owner["access_token"]))

    assert response.status_code == 200
    assert response.json() == {"delivered": 0, "removed": 0, "failed": 0}
    assert google.token_requests == 0
    assert google.sent == []
