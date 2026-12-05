"""Push service internals: credentials, Google's replies, device clean-up and the best-effort inbound push."""

import asyncio
import hashlib
import json
from functools import lru_cache
from uuid import uuid4

import httpx
import pytest
from cryptography.hazmat.primitives import serialization
from cryptography.hazmat.primitives.asymmetric import rsa
from fastapi.testclient import TestClient
from sqlalchemy.orm import Session

from app.config import settings
from app.models.models import Device
from app.services import push
from app.services.push import (
    FcmClient,
    FcmOutcome,
    PushNotConfiguredError,
    PushSummary,
    PushUnavailableError,
    ServiceAccount,
    hash_push_token,
    load_service_account,
    notify_new_message,
    push_configured,
    push_to_tenant,
    push_to_user,
)
from tests.support import Seed, rows, run_db, sync_engine, utc_now_naive
from tests.test_devices_api import FakeGoogle

FCM_PROJECT = "voicedesk-test"
TOKEN_URI = "https://oauth2.googleapis.com/token"
TOKEN_REPLY = httpx.Response(200, json={"access_token": "ya29.test", "expires_in": 3599})


@lru_cache(maxsize=1)
def _private_pem() -> str:
    key = rsa.generate_private_key(public_exponent=65537, key_size=2048)
    return key.private_bytes(
        encoding=serialization.Encoding.PEM,
        format=serialization.PrivateFormat.PKCS8,
        encryption_algorithm=serialization.NoEncryption(),
    ).decode()


def _write_service_account(path, private_key: str | None = None) -> str:
    path.write_text(
        json.dumps(
            {
                "client_email": "push@voicedesk-test.iam.gserviceaccount.com",
                "private_key": private_key or _private_pem(),
                "token_uri": TOKEN_URI,
            }
        ),
        encoding="utf-8",
    )
    return str(path)


@pytest.fixture
def fcm_on(monkeypatch, tmp_path) -> str:
    path = _write_service_account(tmp_path / "service-account.json")
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", FCM_PROJECT)
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", path)
    return path


@pytest.fixture
def google(monkeypatch, fcm_on) -> FakeGoogle:
    fake = FakeGoogle()
    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(fake.handler))
    return fake


def _client_for(http: httpx.AsyncClient, account: ServiceAccount | None = None) -> FcmClient:
    account = account or ServiceAccount(client_email="push@voicedesk-test", private_key=_private_pem(), token_uri=TOKEN_URI)
    return FcmClient(project_id=FCM_PROJECT, account=account, http=http)


def _add_device(tenant_id, user_id, push_token: str) -> None:
    with Session(sync_engine) as session:
        session.add(
            Device(
                id=uuid4(),
                tenant_id=tenant_id,
                user_id=user_id,
                platform="android",
                token_hash=hash_push_token(push_token),
                sealed_token=push.get_secret_box().seal({"push_token": push_token}),
                created_at=utc_now_naive(),
                last_seen_at=utc_now_naive(),
                updated_at=utc_now_naive(),
            )
        )
        session.commit()


def test_the_token_hash_is_a_stable_sha256_digest() -> None:
    assert hash_push_token("abc") == hashlib.sha256(b"abc").hexdigest()
    assert len(hash_push_token("abc")) == 64


def test_push_is_off_until_both_the_project_and_the_key_file_are_set(monkeypatch, tmp_path) -> None:
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "")
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", "")
    assert push_configured() is False
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", FCM_PROJECT)
    assert push_configured() is False
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", str(tmp_path / "missing.json"))
    assert push_configured() is False
    monkeypatch.setattr(settings, "FCM_SERVICE_ACCOUNT_FILE", _write_service_account(tmp_path / "present.json"))
    assert push_configured() is True


def test_a_service_account_file_needs_an_email_and_a_key(tmp_path) -> None:
    no_key = tmp_path / "no-key.json"
    no_key.write_text(json.dumps({"client_email": "push@x"}), encoding="utf-8")
    not_json = tmp_path / "not-json.json"
    not_json.write_text("{", encoding="utf-8")
    as_list = tmp_path / "list.json"
    as_list.write_text("[1]", encoding="utf-8")

    for path in (no_key, not_json, as_list, tmp_path / "absent.json"):
        with pytest.raises(PushNotConfiguredError):
            load_service_account(str(path))


def test_the_token_uri_defaults_to_google(tmp_path) -> None:
    path = tmp_path / "service-account.json"
    path.write_text(json.dumps({"client_email": "push@x", "private_key": "key"}), encoding="utf-8")

    account = load_service_account(str(path))

    assert account.token_uri == TOKEN_URI
    assert account.client_email == "push@x"


@pytest.mark.parametrize(
    "token_reply",
    [
        httpx.Response(200, content=b"not json"),
        httpx.Response(200, json={}),
        httpx.Response(200, json={"access_token": ""}),
        httpx.Response(200, json=["unexpected"]),
    ],
)
def test_an_unusable_token_reply_from_google_is_unavailable(token_reply) -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return token_reply

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await _client_for(http).send("t", title="T", body="B", data={})

    with pytest.raises(PushUnavailableError):
        asyncio.run(send())


def test_a_network_failure_reaching_google_for_a_token_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        raise httpx.ConnectError("unreachable", request=request)

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await _client_for(http).send("t", title="T", body="B", data={})

    with pytest.raises(PushUnavailableError):
        asyncio.run(send())


def test_a_rejected_service_account_is_unavailable() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        return httpx.Response(400, json={"error": "invalid_grant"})

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await _client_for(http).send("t", title="T", body="B", data={})

    with pytest.raises(PushUnavailableError):
        asyncio.run(send())


def test_a_private_key_that_cannot_sign_is_not_configured() -> None:
    account = ServiceAccount(client_email="push@x", private_key="not a key", token_uri=TOKEN_URI)

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(lambda request: TOKEN_REPLY)) as http:
            return await _client_for(http, account).send("t", title="T", body="B", data={})

    with pytest.raises(PushNotConfiguredError):
        asyncio.run(send())


@pytest.mark.parametrize(
    ("status", "reply", "outcome"),
    [
        (200, {"name": "messages/1"}, FcmOutcome.DELIVERED),
        (404, {"error": {"status": "NOT_FOUND", "details": [{"errorCode": "UNREGISTERED"}]}}, FcmOutcome.INVALID_TOKEN),
        (
            400,
            {"error": {"status": "INVALID_ARGUMENT", "message": "The registration token is not a valid FCM token"}},
            FcmOutcome.INVALID_TOKEN,
        ),
        (400, {"error": {"status": "INVALID_ARGUMENT", "message": "Bad payload"}}, FcmOutcome.FAILED),
        (404, {"error": {"status": "NOT_FOUND", "details": [1, {"errorCode": 5}]}}, FcmOutcome.FAILED),
        (403, {"error": ["not a mapping"]}, FcmOutcome.FAILED),
        (500, None, FcmOutcome.FAILED),
    ],
)
def test_each_fcm_reply_maps_to_one_outcome(status: int, reply, outcome: FcmOutcome) -> None:
    body = b"not json" if reply is None else json.dumps(reply).encode()

    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return TOKEN_REPLY
        return httpx.Response(status, content=body)

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await _client_for(http).send("t", title="T", body="B", data={})

    assert asyncio.run(send()) is outcome


def test_a_push_that_cannot_reach_fcm_counts_as_failed() -> None:
    def handler(request: httpx.Request) -> httpx.Response:
        if request.url.host == "oauth2.googleapis.com":
            return TOKEN_REPLY
        raise httpx.ConnectError("unreachable", request=request)

    async def send() -> FcmOutcome:
        async with httpx.AsyncClient(transport=httpx.MockTransport(handler)) as http:
            return await _client_for(http).send("t", title="T", body="B", data={})

    assert asyncio.run(send()) is FcmOutcome.FAILED


def test_one_access_token_serves_every_send_in_a_batch() -> None:
    fake = FakeGoogle()

    async def run() -> None:
        async with httpx.AsyncClient(transport=httpx.MockTransport(fake.handler)) as http:
            client = _client_for(http)
            await client.send("t1", title="T", body="B", data={})
            await client.send("t2", title="T", body="B", data={})

    asyncio.run(run())

    assert fake.token_requests == 1
    assert len(fake.sent) == 2


def test_pushes_refuse_to_run_without_credentials(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-svc-off")
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "")

    async def work(db):
        await push_to_user(db, user_id=owner["user_id"], title="T", body="B", data={})

    with pytest.raises(PushNotConfiguredError):
        run_db(work)


def test_a_workspace_with_no_devices_gets_an_empty_summary(client: TestClient, seed: Seed, google: FakeGoogle) -> None:
    owner = seed.owner("acme-svc-empty")

    async def work(db):
        return await push_to_tenant(db, tenant_id=owner["tenant_id"], title="T", body="B", data={})

    assert run_db(work) == PushSummary(delivered=0, removed=0, failed=0)
    assert google.token_requests == 0


def test_a_device_whose_token_cannot_be_opened_is_counted_as_failed(
    client: TestClient, seed: Seed, google: FakeGoogle
) -> None:
    owner = seed.owner("acme-svc-garbled")
    with Session(sync_engine) as session:
        session.add(
            Device(
                id=uuid4(),
                tenant_id=owner["tenant_id"],
                user_id=owner["user_id"],
                platform="ios",
                token_hash="a" * 64,
                sealed_token="not-a-fernet-token",
                created_at=utc_now_naive(),
                last_seen_at=utc_now_naive(),
                updated_at=utc_now_naive(),
            )
        )
        session.commit()

    async def work(db):
        return await push_to_user(db, user_id=owner["user_id"], title="T", body="B", data={})

    assert run_db(work) == PushSummary(delivered=0, removed=0, failed=1)
    assert google.sent == []


def test_a_push_to_the_workspace_reaches_its_devices_and_no_other(
    client: TestClient, seed: Seed, google: FakeGoogle
) -> None:
    owner = seed.owner("acme-svc-tenant")
    other = seed.owner("globex-svc-tenant")
    _add_device(owner["tenant_id"], owner["user_id"], "fcm-tenant-mine")
    _add_device(other["tenant_id"], other["user_id"], "fcm-tenant-theirs")

    async def work(db):
        return await push_to_tenant(db, tenant_id=owner["tenant_id"], title="T", body="B", data={"type": "x"})

    assert run_db(work) == PushSummary(delivered=1, removed=0, failed=0)
    assert [entry["body"]["message"]["token"] for entry in google.sent] == ["fcm-tenant-mine"]


def test_an_inbound_notice_names_the_conversation_and_not_the_contact(
    client: TestClient, seed: Seed, google: FakeGoogle
) -> None:
    owner = seed.owner("acme-svc-notice")
    _add_device(owner["tenant_id"], owner["user_id"], "fcm-notice")
    conversation_id = uuid4()

    async def work(db):
        await notify_new_message(db, tenant_id=owner["tenant_id"], conversation_id=conversation_id)

    run_db(work)

    message = google.sent[0]["body"]["message"]
    assert message["data"] == {"type": "inbound_message", "conversation_id": str(conversation_id)}
    assert message["notification"] == {"title": "New message", "body": "A contact wrote to your workspace."}


def test_an_inbound_notice_does_nothing_when_push_is_off(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-svc-quiet")
    _add_device(owner["tenant_id"], owner["user_id"], "fcm-quiet")
    monkeypatch.setattr(settings, "FCM_PROJECT_ID", "")

    async def work(db):
        await notify_new_message(db, tenant_id=owner["tenant_id"], conversation_id=uuid4())

    run_db(work)
    assert len(rows(Device)) == 1


def test_an_inbound_notice_that_fails_is_logged_and_never_raised(
    client: TestClient, seed: Seed, monkeypatch, fcm_on
) -> None:
    owner = seed.owner("acme-svc-broken")
    _add_device(owner["tenant_id"], owner["user_id"], "fcm-broken")

    def refused(request: httpx.Request) -> httpx.Response:
        return httpx.Response(401, json={"error": "invalid_grant"})

    monkeypatch.setattr(push, "HTTP_TRANSPORT", httpx.MockTransport(refused))

    async def work(db):
        await notify_new_message(db, tenant_id=owner["tenant_id"], conversation_id=uuid4())

    run_db(work)
    assert len(rows(Device)) == 1
