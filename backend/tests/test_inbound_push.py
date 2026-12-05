"""An inbound text pushes the workspace's devices once. A push problem never fails the webhook that stored the text."""

import json
from functools import lru_cache

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import settings
from app.models.models import Conversation, Device, Message
from app.services import push
from tests.support import Seed, connect_twilio, rows
from tests.test_devices_api import FakeGoogle

PUBLIC = "https://voice.voicedesk.test"
TOKEN = "f" * 32
INBOUND = "/api/v1/messaging/twilio/inbound"
OUR_NUMBER = "+15550100"
DEVICES = "/api/v1/devices"


@lru_cache(maxsize=1)
def _private_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


@pytest.fixture
def workspace(client: TestClient, seed: Seed, monkeypatch, tmp_path) -> dict:
    """A workspace with a Twilio number, one registered phone, and Firebase configured against a fake Google."""
    owner = seed.owner("acme-inbound-push")
    connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], OUR_NUMBER)
    response = client.post(
        DEVICES,
        json={"push_token": "fcm-inbound", "platform": "android"},
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 201, response.text
    account = tmp_path / "service-account.json"
    account.write_text(
        json.dumps(
            {
                "client_email": "push@voicedesk-test.iam.gserviceaccount.com",
                "private_key": _private_pem(),
                "token_uri": "https://oauth2.googleapis.com/token",
            }
        ),
        encoding="utf-8",
    )
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "voicedesk-test")
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", str(account))
    fake = FakeGoogle()
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))
    return {"owner": owner, "google": fake}


def _post_text(client: TestClient, sid: str, body: str):
    params = {"To": OUR_NUMBER, "From": "+15550123", "Body": body, "MessageSid": sid}
    signature = RequestValidator(TOKEN).compute_signature(PUBLIC + INBOUND, params)
    return client.post(INBOUND, data=params, headers={"X-Twilio-Signature": signature})


def test_a_new_text_pushes_the_workspace_once_with_the_conversation_id(client: TestClient, workspace: dict) -> None:
    response = _post_text(client, "SMpush1", "Are you open today?")

    assert response.status_code == 200
    conversation = rows(Conversation, Conversation.tenant_id == workspace["owner"]["tenant_id"])[0]
    google = workspace["google"]
    assert len(google.sent) == 1
    message = google.sent[0]["body"]["message"]
    assert message["token"] == "fcm-inbound"
    assert message["data"] == {"type": "inbound_message", "conversation_id": str(conversation.id)}
    assert len(rows(Message, Message.provider_message_id == "SMpush1")) == 1


def test_a_redelivered_text_does_not_push_a_second_time(client: TestClient, workspace: dict) -> None:
    _post_text(client, "SMpush2", "Hello")

    response = _post_text(client, "SMpush2", "Hello")

    assert response.status_code == 200
    assert len(workspace["google"].sent) == 1


def test_a_text_is_stored_and_the_webhook_succeeds_when_push_is_off(
    client: TestClient, workspace: dict, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "")

    response = _post_text(client, "SMpush3", "Hello")

    assert response.status_code == 200
    assert workspace["google"].sent == []
    assert len(rows(Message, Message.provider_message_id == "SMpush3")) == 1


def test_a_refused_push_keeps_the_text_and_the_device(client: TestClient, workspace: dict, monkeypatch) -> None:
    refused = FakeGoogle(token_status=401)
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(refused.handler))

    response = _post_text(client, "SMpush4", "Hello")

    assert response.status_code == 200
    assert len(rows(Message, Message.provider_message_id == "SMpush4")) == 1
    assert len(rows(Device)) == 1


def test_a_device_google_no_longer_accepts_is_removed_by_the_inbound_push(
    client: TestClient, workspace: dict, monkeypatch
) -> None:
    gone = FakeGoogle(
        send_replies=[
            (404, {"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}),
        ]
    )
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(gone.handler))

    response = _post_text(client, "SMpush5", "Hello")

    assert response.status_code == 200
    assert rows(Device) == []


def test_an_unexpected_failure_in_the_push_never_fails_the_webhook(
    client: TestClient, workspace: dict, monkeypatch
) -> None:
    async def broken(*args, **kwargs):
        raise RuntimeError("push store unavailable")

    monkeypatch.setattr(push, "push_to_tenant", broken)

    response = _post_text(client, "SMpush6", "Hello")

    assert response.status_code == 200
    assert len(rows(Message, Message.provider_message_id == "SMpush6")) == 1
