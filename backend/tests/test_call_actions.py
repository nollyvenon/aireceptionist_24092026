"""Call actions: live transfers, outbound calls and audited recording access."""

from datetime import datetime
from uuid import UUID, uuid4

import httpx
import pytest
from fastapi.testclient import TestClient
from twilio.base.exceptions import TwilioException

from app.api.v1 import calls as calls_api
from app.config import settings
from app.models.models import AuditLog, Call, PhoneNumber, Tenant
from app.services import call_lifecycle
from tests.support import (
    FakeTwilio,
    Seed,
    connect_twilio,
    rows,
    save_receptionist,
    update_row,
)

CALL_SID = "CA" + "7" * 32
MONDAY_3AM_UTC = datetime(2026, 12, 7, 3, 0)  # naive UTC, as utc_now() returns
MONDAY_10AM_UTC = datetime(2026, 12, 7, 10, 0)
BUSINESS_HOURS = {
    "enabled": True,
    "timezone": "UTC",
    "windows": {"mon": [{"start": "09:00", "end": "17:00"}]},
}
PUBLIC = "https://voice.voicedesk.test"


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def _grant_voice(client: TestClient, owner: dict, contact_id: UUID, status: str = "granted") -> None:
    response = client.post(
        f"/api/v1/contacts/{contact_id}/consent",
        json={"channel": "voice", "status": status, "source": "web form"},
        headers=_headers(owner),
    )
    assert response.status_code == 201, response.text


def _outbound_setup(client: TestClient, seed: Seed, slug: str, *, consent: bool = True, connected: bool = True):
    owner = seed.owner(slug)
    # Outbound calling is an included feature of the professional plan; the starter plan refuses it.
    # Plan refusal itself is covered in test_billing_enforcement.py.
    update_row(Tenant, owner["tenant_id"], plan="professional")
    if connected:
        connect_twilio(client, owner)
    contact_id = seed.contact(owner["tenant_id"], "Grace", phone="+15550123")
    number_id = seed.phone_number(owner["tenant_id"], "+15550100", recording_enabled=False)
    if consent:
        _grant_voice(client, owner, contact_id)
    return owner, contact_id, number_id


def _place(client: TestClient, owner: dict, contact_id: UUID, number_id: UUID, purpose: str = "Confirm your visit"):
    return client.post(
        "/api/v1/calls/outbound",
        json={"contact_id": str(contact_id), "phone_number_id": str(number_id), "purpose": purpose},
        headers=_headers(owner),
    )


# --- live transfer -----------------------------------------------------------


def test_a_transfer_goes_through_twilio_and_is_audited(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-transfer")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)
    connect_twilio(client, owner)
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer",
        params={"to_number": "+1 (555) 010-0199"},
        headers=_headers(owner),
    )

    assert response.status_code == 200
    assert provider.transfers == [(CALL_SID, "+15550100199")]
    (call,) = rows(Call, Call.id == call_id)
    assert call.status == "transferred"
    (entry,) = rows(AuditLog, AuditLog.action == "call.transfer")
    assert entry.resource_id == str(call_id)
    assert entry.changes == {"to_number": "+15550100199"}


@pytest.mark.parametrize(
    ("status", "call_sid", "slug"),
    [("completed", CALL_SID, "acme-transfer-done"), ("connected", None, "acme-transfer-nosid")],
)
def test_only_a_connected_call_with_a_provider_sid_can_be_transferred(
    client: TestClient, seed: Seed, monkeypatch, status: str, call_sid: str | None, slug: str
) -> None:
    owner = seed.owner(slug)
    call_id = seed.call(owner["tenant_id"], status=status, call_sid=call_sid)
    connect_twilio(client, owner)
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "+15550199"}, headers=_headers(owner)
    )

    assert response.status_code == 409
    assert provider.transfers == []


def test_a_transfer_to_something_that_is_not_a_phone_number_is_rejected(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-transfer-bad")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)
    connect_twilio(client, owner)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "not-a-number"}, headers=_headers(owner)
    )

    assert response.status_code == 422


def test_a_transfer_twilio_rejects_leaves_the_call_connected(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-transfer-rejected")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)
    connect_twilio(client, owner)
    FakeTwilio(transfer_error=TwilioException("rejected")).install(monkeypatch, call_lifecycle)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "+15550199"}, headers=_headers(owner)
    )

    assert response.status_code == 502
    (call,) = rows(Call, Call.id == call_id)
    assert call.status == "connected"


def test_a_network_failure_during_a_transfer_is_a_bad_gateway(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-transfer-network")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)
    connect_twilio(client, owner)
    FakeTwilio(transfer_error=ConnectionError("network down")).install(monkeypatch, call_lifecycle)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "+15550199"}, headers=_headers(owner)
    )

    assert response.status_code == 502


def test_a_transfer_without_a_twilio_connection_is_unavailable(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-transfer-noconn")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "+15550199"}, headers=_headers(owner)
    )

    assert response.status_code == 503
    assert "Settings > Providers" in response.json()["detail"]


def test_viewers_cannot_transfer_calls(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-transfer-viewer")
    call_id = seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-transfer-viewer"))

    response = client.post(
        f"/api/v1/calls/{call_id}/transfer", params={"to_number": "+15550199"}, headers=Seed.headers(viewer)
    )

    assert response.status_code == 403


# --- outbound calls ----------------------------------------------------------


def test_an_outbound_call_is_placed_after_consent_and_audited(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out")
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 201, response.text
    body = response.json()
    assert body["status"] == "ringing"
    (placed,) = provider.created
    assert placed["from_number"] == "+15550100"
    assert placed["to_number"] == "+15550123"
    assert placed["twiml_url"] == f"{PUBLIC}/api/v1/telephony/twilio/voice?call_id={body['id']}"
    assert placed["status_callback"] == f"{PUBLIC}/api/v1/telephony/twilio/status"
    (call,) = rows(Call, Call.id == UUID(body["id"]))
    assert call.call_sid == "CA" + "9" * 32
    assert call.call_metadata["purpose"] == "Confirm your visit"
    (entry,) = rows(AuditLog, AuditLog.action == "call.outbound.start")
    assert entry.changes == {"contact_id": str(contact_id), "purpose": "Confirm your visit"}


def test_an_outbound_call_is_refused_without_voice_consent(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-none", consent=False)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 409
    assert "consent is not granted" in response.json()["detail"]
    assert rows(Call) == []


def test_an_outbound_call_is_refused_after_consent_is_revoked(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-revoked")
    _grant_voice(client, owner, contact_id, status="revoked")
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 409


def test_an_outbound_call_is_refused_outside_business_hours(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-hours")
    save_receptionist(client, owner, business_hours=BUSINESS_HOURS)
    monkeypatch.setattr(calls_api, "utc_now", lambda: MONDAY_3AM_UTC)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 409
    assert "business hours" in response.json()["detail"]


def test_an_outbound_call_is_allowed_inside_business_hours(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-open")
    save_receptionist(client, owner, business_hours=BUSINESS_HOURS)
    monkeypatch.setattr(calls_api, "utc_now", lambda: MONDAY_10AM_UTC)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 201


def test_an_outbound_call_is_refused_at_the_concurrent_call_limit(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-busy")
    save_receptionist(client, owner, max_concurrent_calls=1)
    seed.call(owner["tenant_id"], status="connected")
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 409
    assert "concurrent call limit" in response.json()["detail"]


def test_a_contact_without_a_valid_phone_number_cannot_be_called(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-out-badphone")
    update_row(Tenant, owner["tenant_id"], plan="professional")
    connect_twilio(client, owner)
    contact_id = seed.contact(owner["tenant_id"], "Grace", phone="call me maybe")
    number_id = seed.phone_number(owner["tenant_id"], recording_enabled=False)
    _grant_voice(client, owner, contact_id)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 409
    assert "no valid phone number" in response.json()["detail"]


def test_an_unknown_contact_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-out-nocontact")
    number_id = seed.phone_number(owner["tenant_id"], recording_enabled=False)

    response = _place(client, owner, uuid4(), number_id)

    assert response.status_code == 404
    assert response.json()["detail"] == "Contact not found"


@pytest.mark.parametrize("deactivate", [False, True])
def test_an_unknown_or_inactive_number_is_not_found(client: TestClient, seed: Seed, deactivate: bool) -> None:
    owner = seed.owner("acme-out-inactive" if deactivate else "acme-out-unknown")
    contact_id = seed.contact(owner["tenant_id"], "Grace", phone="+15550123")
    number_id = uuid4() if not deactivate else seed.phone_number(owner["tenant_id"], recording_enabled=False)
    if deactivate:
        update_row(PhoneNumber, number_id, is_active=False)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 404
    assert response.json()["detail"] == "Phone number not found"


def test_a_call_the_provider_rejects_is_recorded_as_failed(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-rejected")
    FakeTwilio(create_error=TwilioException("invalid number")).install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 502
    (call,) = rows(Call)
    assert call.status == "failed"
    assert call.call_sid is None
    assert call.call_metadata["provider_error"] == "TwilioException"


def test_an_outbound_call_needs_a_public_address_for_its_webhooks(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-nourl")
    monkeypatch.setattr(settings, "PUBLIC_BASE_URL", None)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 503
    assert rows(Call) == []


def test_an_outbound_call_without_a_twilio_connection_is_unavailable(client: TestClient, seed: Seed) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-noconn", connected=False)

    response = _place(client, owner, contact_id, number_id)

    assert response.status_code == 503
    assert rows(Call) == []


def test_viewers_cannot_start_outbound_calls(client: TestClient, seed: Seed) -> None:
    owner, contact_id, number_id = _outbound_setup(client, seed, "acme-out-viewer")
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-out-viewer"))

    response = client.post(
        "/api/v1/calls/outbound",
        json={"contact_id": str(contact_id), "phone_number_id": str(number_id), "purpose": "Confirm your visit"},
        headers=Seed.headers(viewer),
    )

    assert response.status_code == 403


# --- recordings ---------------------------------------------------------------

RECORDING_URL = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE1.mp3"


def _recorded_call(seed: Seed, tenant_id: UUID, *, recording_url: str | None = RECORDING_URL) -> UUID:
    return seed.call(tenant_id, status="completed", call_sid=CALL_SID, recording_url=recording_url)


def test_a_recording_is_streamed_through_the_api_and_every_access_is_audited(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-rec")
    call_id = _recorded_call(seed, owner["tenant_id"])
    connect_twilio(client, owner)
    fetched: list[tuple[str, str, str]] = []

    async def fake_download(url: str, account_sid: str, auth_token: str) -> bytes:
        fetched.append((url, account_sid, auth_token))
        return b"ID3-audio"

    monkeypatch.setattr(calls_api, "download_recording_audio", fake_download)

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=_headers(owner))

    assert response.status_code == 200
    assert response.content == b"ID3-audio"
    assert response.headers["content-type"] == "audio/mpeg"
    assert response.headers["cache-control"] == "private, no-store"
    assert fetched == [(RECORDING_URL, "AC" + "e" * 32, "f" * 32)]
    assert len(rows(AuditLog, AuditLog.action == "call.recording.access")) == 1


def test_a_call_without_a_recording_has_nothing_to_stream(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-none")
    connect_twilio(client, owner)
    call_id = _recorded_call(seed, owner["tenant_id"], recording_url=None)

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=_headers(owner))

    assert response.status_code == 404


def test_a_recording_needs_a_twilio_connection(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-noconn")
    call_id = _recorded_call(seed, owner["tenant_id"])

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=_headers(owner))

    assert response.status_code == 503


@pytest.mark.parametrize(
    "failure",
    [httpx.ConnectError("unreachable"), ValueError("Recording exceeds the maximum size")],
)
def test_a_recording_the_provider_cannot_return_is_a_bad_gateway(
    client: TestClient, seed: Seed, monkeypatch, failure: Exception
) -> None:
    owner = seed.owner("acme-rec-fail")
    call_id = _recorded_call(seed, owner["tenant_id"])
    connect_twilio(client, owner)

    async def failing_download(url: str, account_sid: str, auth_token: str) -> bytes:
        raise failure

    monkeypatch.setattr(calls_api, "download_recording_audio", failing_download)

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=_headers(owner))

    assert response.status_code == 502
    assert rows(AuditLog, AuditLog.action == "call.recording.access") == []


def test_another_workspaces_recording_looks_missing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-owner")
    intruder = seed.owner("acme-rec-intruder")
    call_id = _recorded_call(seed, owner["tenant_id"])
    connect_twilio(client, intruder)

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=_headers(intruder))

    assert response.status_code == 404


def test_viewers_cannot_listen_to_recordings(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-viewer")
    call_id = _recorded_call(seed, owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-rec-viewer"))

    response = client.get(f"/api/v1/calls/{call_id}/recording", headers=Seed.headers(viewer))

    assert response.status_code == 403
