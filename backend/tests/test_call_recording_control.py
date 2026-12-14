"""Manual call recording: a workspace user starts or stops recording a connected call through Twilio."""

import pytest
from fastapi.testclient import TestClient
from twilio.base.exceptions import TwilioException

from app.models.models import AuditLog, Call
from app.services import call_lifecycle
from tests.support import FakeTwilio, Seed, connect_twilio, rows

CALL_SID = "CA" + "7" * 32
RECORDING_SID = "RE" + "8" * 32
PUBLIC = "https://voice.voicedesk.test"
RECORD = "/api/v1/calls/{call_id}/record"


def _headers(owner: dict) -> dict:
    return Seed.headers(owner["access_token"])


def _live_call(seed: Seed, tenant_id, *, meta: dict | None = None, call_sid: str | None = CALL_SID) -> str:
    return str(seed.call(tenant_id, status="connected", call_sid=call_sid, call_metadata=meta or {}))


def _record(client: TestClient, owner_or_headers: dict, call_id: str, action: str):
    headers = owner_or_headers if "Authorization" in owner_or_headers else _headers(owner_or_headers)
    return client.post(RECORD.format(call_id=call_id), json={"action": action}, headers=headers)


def _state(call_id: str) -> dict:
    (call,) = rows(Call, Call.id == call_id)
    return call.call_metadata


def test_starting_a_recording_is_sent_to_twilio_with_the_callback_and_audited(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-rec-start")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 200, response.text
    assert response.json() == {"call_id": call_id, "recording_status": "in_progress"}
    assert provider.recordings_started == [(CALL_SID, f"{PUBLIC}/api/v1/telephony/twilio/recording")]
    state = _state(call_id)
    assert state["recording_status"] == "in_progress"
    assert state["recording_sid"] == RECORDING_SID
    (entry,) = rows(AuditLog, AuditLog.action == "call.recording.start", AuditLog.tenant_id == owner["tenant_id"])
    assert entry.resource_id == call_id
    assert entry.changes == {"recording_status": "in_progress"}


def test_stopping_a_recording_stops_it_at_twilio_and_is_audited(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-stop")
    connect_twilio(client, owner)
    call_id = _live_call(
        seed, owner["tenant_id"], meta={"recording_status": "in_progress", "recording_sid": RECORDING_SID}
    )
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "stop")

    assert response.status_code == 200, response.text
    assert response.json()["recording_status"] == "stopped"
    assert provider.recordings_stopped == [(CALL_SID, RECORDING_SID)]
    assert _state(call_id)["recording_status"] == "stopped"
    assert rows(AuditLog, AuditLog.action == "call.recording.stop", AuditLog.tenant_id == owner["tenant_id"])


def test_a_stopped_recording_can_be_started_again(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-restart")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"], meta={"recording_status": "stopped", "recording_sid": RECORDING_SID})
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 200
    assert _state(call_id)["recording_status"] == "in_progress"
    assert len(provider.recordings_started) == 1


def test_a_second_start_while_recording_is_a_conflict(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-double")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"], meta={"recording_status": "in_progress", "recording_sid": RECORDING_SID})
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 409
    assert "already being recorded" in response.json()["detail"]
    assert provider.recordings_started == []


def test_stopping_a_call_that_is_not_recording_is_a_conflict(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-idle")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "stop")

    assert response.status_code == 409
    assert "No recording is in progress" in response.json()["detail"]
    assert provider.recordings_stopped == []


def test_a_recording_that_failed_cannot_be_stopped(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-failed")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"], meta={"recording_status": "failed"})
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "stop")

    assert response.status_code == 409
    assert provider.recordings_stopped == []


@pytest.mark.parametrize("action", ["start", "stop"])
def test_only_a_connected_call_can_be_recorded(client: TestClient, seed: Seed, monkeypatch, action: str) -> None:
    owner = seed.owner(f"acme-rec-ended-{action}")
    connect_twilio(client, owner)
    call_id = str(seed.call(owner["tenant_id"], status="completed", call_sid=CALL_SID))
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, action)

    assert response.status_code == 409
    assert "Only a connected call can be recorded" in response.json()["detail"]
    assert provider.recordings_started == [] and provider.recordings_stopped == []


def test_a_connected_call_without_a_provider_sid_cannot_be_recorded(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-rec-nosid")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"], call_sid=None)
    FakeTwilio().install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 409


def test_an_unknown_action_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-badaction")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])

    response = _record(client, owner, call_id, "pause")

    assert response.status_code == 422


def test_extra_fields_are_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-extra")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])

    response = client.post(
        RECORD.format(call_id=call_id), json={"action": "start", "delete_all": True}, headers=_headers(owner)
    )

    assert response.status_code == 422


def test_a_provider_rejection_leaves_the_recording_state_unchanged(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-rec-rejected")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])
    FakeTwilio(recording_error=TwilioException("not allowed")).install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 502
    assert "recording change" in response.json()["detail"]
    assert "recording_status" not in _state(call_id)
    assert rows(AuditLog, AuditLog.action == "call.recording.start") == []


def test_a_network_failure_while_stopping_is_a_bad_gateway(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-netstop")
    connect_twilio(client, owner)
    call_id = _live_call(
        seed, owner["tenant_id"], meta={"recording_status": "in_progress", "recording_sid": RECORDING_SID}
    )
    FakeTwilio(recording_error=ConnectionError("network down")).install(monkeypatch, call_lifecycle)

    response = _record(client, owner, call_id, "stop")

    assert response.status_code == 502
    assert _state(call_id)["recording_status"] == "in_progress"


def test_recording_without_a_twilio_connection_is_unavailable(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-rec-noconn")
    call_id = _live_call(seed, owner["tenant_id"])

    response = _record(client, owner, call_id, "start")

    assert response.status_code == 503
    assert "Settings > Providers" in response.json()["detail"]


def test_another_workspaces_call_looks_missing(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-owner")
    intruder = seed.owner("acme-rec-intruder")
    connect_twilio(client, intruder)
    call_id = _live_call(seed, owner["tenant_id"])
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = _record(client, intruder, call_id, "start")

    assert response.status_code == 404
    assert provider.recordings_started == []


def test_viewers_cannot_change_recording(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-rec-viewer")
    connect_twilio(client, owner)
    call_id = _live_call(seed, owner["tenant_id"])
    viewer = seed.login(seed.member(owner["tenant_id"], "viewer", "acme-rec-viewer"))
    provider = FakeTwilio()
    provider.install(monkeypatch, call_lifecycle)

    response = client.post(RECORD.format(call_id=call_id), json={"action": "start"}, headers=Seed.headers(viewer))

    assert response.status_code == 403
    assert provider.recordings_started == []
