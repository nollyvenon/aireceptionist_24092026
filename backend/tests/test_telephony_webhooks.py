"""Twilio webhooks: signed requests only, one record per call, and turns answered from the workspace's own data."""

from datetime import datetime
from uuid import UUID, uuid4
from xml.etree import ElementTree

import pytest
from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.api.v1 import telephony as telephony_api
from app.models.models import Appointment, BackgroundJob, Call, Contact, PhoneNumber
from app.services import receptionist_flow
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.voice_receptionist import (
    APPOINTMENT_TEXT,
    GOODBYE_TEXT,
    HANDOFF_UNAVAILABLE_TEXT,
    LEAD_TEXT,
    NO_ANSWER_TEXT,
    SILENCE_TEXT,
    TURN_LIMIT_TEXT,
)
from tests.support import FakeTwilio, Seed, connect_twilio, rows, save_receptionist, update_row

PUBLIC = "https://voice.voicedesk.test"
TOKEN = "f" * 32
WRONG_TOKEN = "0" * 32
CALL_SID = "CA" + "1" * 32
RECORDING_SID = "RE" + "3" * 32
RECORDING_URL = "https://api.twilio.com/2010-04-01/Accounts/AC1/Recordings/RE3"
VOICE = "/api/v1/telephony/twilio/voice"
SPEECH = "/api/v1/telephony/twilio/speech"
STATUS = "/api/v1/telephony/twilio/status"
RECORDING = "/api/v1/telephony/twilio/recording"
MONDAY_3AM_UTC = datetime(2026, 12, 7, 3, 0)  # naive UTC, as utc_now() returns
BUSINESS_HOURS = {
    "enabled": True,
    "timezone": "UTC",
    "windows": {"mon": [{"start": "09:00", "end": "17:00"}]},
}


def post_signed(client: TestClient, path: str, params: dict, *, token: str = TOKEN):
    """Post a form the way Twilio does: signed over the public URL with the workspace's own token."""
    signature = RequestValidator(token).compute_signature(PUBLIC + path, params)
    return client.post(path, data=params, headers={"X-Twilio-Signature": signature})


def xml(body: str) -> ElementTree.Element:
    return ElementTree.fromstring(body)


def say_texts(body: str) -> list[str | None]:
    return [node.text for node in xml(body).iter("Say")]


def workspace(client: TestClient, seed: Seed, slug: str, *, recording: bool = False, connected: bool = True):
    owner = seed.owner(slug)
    if connected:
        connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], "+15550100", recording_enabled=recording)
    return owner


def number_id_for(owner: dict) -> UUID:
    (number,) = rows(PhoneNumber, PhoneNumber.tenant_id == owner["tenant_id"])
    return number.id


def ring(client: TestClient, *, to: str = "+15550100", caller: str = "+15550123", sid: str = CALL_SID, token: str = TOKEN):
    return post_signed(client, VOICE, {"To": to, "From": caller, "CallSid": sid}, token=token)


def hear(client: TestClient, call_id, speech: str, *, sid: str = CALL_SID, token: str = TOKEN):
    return post_signed(client, f"{SPEECH}?call_id={call_id}", {"CallSid": sid, "SpeechResult": speech}, token=token)


def call_row(sid: str = CALL_SID) -> Call:
    (call,) = rows(Call, Call.call_sid == sid)
    return call


def live_call(client: TestClient, seed: Seed, slug: str, **options):
    owner = workspace(client, seed, slug, **options)
    assert ring(client).status_code == 200
    return owner, call_row().id


# --- inbound calls ------------------------------------------------------------


def test_an_inbound_call_is_answered_with_the_disclosure_and_recorded(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in")

    response = ring(client)

    assert response.status_code == 200
    assert response.headers["content-type"].startswith("application/xml")
    assert "automated AI assistant" in xml(response.text).find("Gather/Say").text
    call = call_row()
    assert call.status == "connected"
    assert call.direction == "inbound"
    assert call.from_number == "+15550123"
    assert call.to_number == "+15550100"


def test_a_retried_inbound_webhook_resumes_the_same_call(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in-retry")

    ring(client)
    response = ring(client)

    assert response.status_code == 200
    assert len(rows(Call, Call.call_sid == CALL_SID)) == 1


def test_an_unknown_number_hears_the_not_in_service_message_and_no_record_is_made(
    client: TestClient, seed: Seed
) -> None:
    workspace(client, seed, "acme-in-unknown")

    response = ring(client, to="+15559990000")

    assert say_texts(response.text) == ["This number is not in service."]
    assert rows(Call) == []


def test_a_call_with_a_bad_signature_is_refused_before_anything_is_recorded(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in-badsig")

    response = ring(client, token=WRONG_TOKEN)

    assert response.status_code == 403
    assert rows(Call) == []


def test_a_call_without_a_signature_header_is_refused(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in-nosig")

    response = client.post(VOICE, data={"To": "+15550100", "From": "+15550123", "CallSid": CALL_SID})

    assert response.status_code == 403
    assert rows(Call) == []


def test_a_workspace_without_twilio_cannot_take_calls(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in-noconn", connected=False)

    response = ring(client)

    assert response.status_code == 503
    assert rows(Call) == []


def test_an_inbound_request_without_a_call_sid_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-in-nosid")

    response = post_signed(client, VOICE, {"To": "+15550100", "From": "+15550123"})

    assert response.status_code == 400


def test_a_suspended_workspace_hears_that_the_number_is_not_in_service(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-in-suspended")
    seed.set_tenant_active(owner["tenant_id"], False)

    response = ring(client)

    assert say_texts(response.text) == ["This number is not in service."]
    assert rows(Call) == []


def test_a_call_outside_business_hours_is_turned_away_and_recorded_as_missed(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = workspace(client, seed, "acme-in-hours")
    save_receptionist(client, owner, business_hours=BUSINESS_HOURS)
    monkeypatch.setattr(telephony_api, "utc_now", lambda: MONDAY_3AM_UTC)

    response = ring(client)

    assert say_texts(response.text) == ["We are closed right now. Please call back during business hours."]
    call = call_row()
    assert call.status == "missed"
    assert call.call_outcome == "after_hours"


def test_a_call_over_the_capacity_limit_hears_the_busy_message(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-in-busy")
    save_receptionist(client, owner, max_concurrent_calls=1)
    seed.call(owner["tenant_id"], status="connected")

    response = ring(client)

    assert say_texts(response.text) == ["All of our lines are busy right now. Please try again shortly."]
    assert call_row().call_outcome == "capacity_reached"


def test_recording_starts_when_the_number_records(client: TestClient, seed: Seed, monkeypatch) -> None:
    workspace(client, seed, "acme-in-rec", recording=True)
    provider = FakeTwilio()
    provider.install(monkeypatch, receptionist_flow)

    response = ring(client)

    assert response.status_code == 200
    assert call_row().call_metadata["recording_status"] == "in_progress"
    assert provider.recordings_started == [(CALL_SID, f"{PUBLIC}/api/v1/telephony/twilio/recording")]


@pytest.mark.parametrize(
    ("error", "expected"),
    [(ProviderNotConfiguredError("no twilio"), "unavailable"), (RuntimeError("provider down"), "failed")],
)
def test_a_recording_that_cannot_start_is_noted_and_the_call_carries_on(
    client: TestClient, seed: Seed, monkeypatch, error: Exception, expected: str
) -> None:
    workspace(client, seed, "acme-in-recfail", recording=True)
    FakeTwilio(recording_error=error).install(monkeypatch, receptionist_flow)

    response = ring(client)

    assert response.status_code == 200
    assert xml(response.text).find("Gather") is not None
    assert call_row().call_metadata["recording_status"] == expected


# --- speech turns -------------------------------------------------------------


def test_silence_asks_the_caller_to_repeat_themselves(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-silence")

    response = hear(client, call_id, "")

    assert say_texts(response.text) == [SILENCE_TEXT]
    assert xml(response.text).find("Gather") is not None


def test_a_question_is_answered_from_the_workspace_documents(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-faq")
    seed.document(
        owner["tenant_id"],
        "Opening hours",
        "We open Monday to Friday from nine until five. We are closed on public holidays.",
    )

    response = hear(client, call_id, "What are your opening hours?")

    assert say_texts(response.text) == ["We open Monday to Friday from nine until five."]
    call = call_row()
    assert call.call_outcome == "answered_question"
    assert call.call_metadata["answer_source"] == "documents"
    assert "Caller: What are your opening hours?" in call.transcript


def test_a_question_the_documents_do_not_answer_is_passed_on_honestly(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-unknown")

    response = hear(client, call_id, "Do you accept crypto?")

    assert say_texts(response.text) == [NO_ANSWER_TEXT]
    assert call_row().call_metadata["answer_source"] == "none"


def test_goodbye_says_farewell_and_hangs_up(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-bye")

    response = hear(client, call_id, "Thanks, goodbye")

    assert say_texts(response.text) == [GOODBYE_TEXT]
    assert xml(response.text).find("Hangup") is not None
    assert call_row().call_outcome == "caller_ended"


def test_a_handoff_dials_the_forwarding_number_and_marks_the_call_transferred(
    client: TestClient, seed: Seed
) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-handoff")
    update_row(PhoneNumber, number_id_for(owner), forwarding_number="+15550999")

    response = hear(client, call_id, "I want to speak to a human")

    assert xml(response.text).find("Dial").text == "+15550999"
    call = call_row()
    assert call.status == "transferred"
    assert call.call_outcome == "transferred"


def test_a_handoff_without_a_forwarding_number_takes_a_callback_request(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-callback")

    response = hear(client, call_id, "Let me talk to a person")

    assert say_texts(response.text) == [HANDOFF_UNAVAILABLE_TEXT]
    assert xml(response.text).find("Hangup") is not None
    (contact,) = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert contact.lead_status == "callback_requested"
    assert contact.phone == "+15550123"
    assert call_row().call_outcome == "callback_requested"


def test_an_appointment_request_is_saved_for_staff_to_confirm(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-appt")

    response = hear(client, call_id, "I would like to book an appointment")

    assert say_texts(response.text) == [APPOINTMENT_TEXT]
    (appointment,) = rows(Appointment, Appointment.tenant_id == owner["tenant_id"])
    assert appointment.status == "requested"
    assert appointment.start_time is None
    assert appointment.apt_metadata["call_id"] == str(call_id)
    assert call_row().call_outcome == "appointment_requested"


def test_a_lead_captures_the_callers_name_and_creates_a_contact(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-lead")

    response = hear(client, call_id, "My name is Ada Lovelace and I want a quote")

    assert say_texts(response.text) == [LEAD_TEXT]
    (contact,) = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert contact.first_name == "Ada"
    assert contact.custom_fields == {"name_confirmed": True}
    assert contact.lead_status == "new"


def test_a_lead_without_a_name_is_kept_as_unknown_until_the_name_is_heard(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-unnamed")

    hear(client, call_id, "I'm interested in pricing")
    (contact,) = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert contact.first_name == "Unknown caller"
    assert contact.custom_fields == {"name_confirmed": False}

    hear(client, call_id, "My name is Grace")
    (contact,) = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert contact.first_name == "Grace"


def test_the_conversation_ends_politely_at_the_turn_limit(client: TestClient, seed: Seed) -> None:
    owner, call_id = live_call(client, seed, "acme-turn-limit")
    save_receptionist(client, owner, max_turns=2)
    hear(client, call_id, "What are your hours?")
    hear(client, call_id, "And where are you?")

    response = hear(client, call_id, "One more question")

    assert say_texts(response.text) == [TURN_LIMIT_TEXT]
    assert xml(response.text).find("Hangup") is not None
    assert call_row().call_outcome == "turn_limit_reached"


def test_a_turn_for_an_unknown_call_is_not_found(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-turn-404")

    response = hear(client, uuid4(), "hello")

    assert response.status_code == 404


def test_a_turn_with_another_calls_sid_is_refused(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-sid")

    response = hear(client, call_id, "hi", sid="CA" + "2" * 32)

    assert response.status_code == 403


def test_a_turn_with_a_bad_signature_is_refused(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-badsig")

    response = hear(client, call_id, "hi", token=WRONG_TOKEN)

    assert response.status_code == 403


def test_a_turn_on_a_finished_call_is_ended_politely(client: TestClient, seed: Seed) -> None:
    _, call_id = live_call(client, seed, "acme-turn-finished")
    update_row(Call, call_id, status="completed")

    response = hear(client, call_id, "hello?")

    assert say_texts(response.text) == ["This call has ended."]


# --- status callbacks ----------------------------------------------------------


def _status(client: TestClient, sid: str, status: str, *, duration: int | None = None, token: str = TOKEN):
    params = {"CallSid": sid, "CallStatus": status}
    if duration is not None:
        params["CallDuration"] = str(duration)
    return post_signed(client, STATUS, params, token=token)


def test_status_callbacks_only_move_a_call_forward_and_queue_one_summary(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-status")
    ring(client)

    assert _status(client, CALL_SID, "ringing").status_code == 200
    assert call_row().status == "connected"

    _status(client, CALL_SID, "completed", duration=42)
    _status(client, CALL_SID, "completed", duration=42)
    _status(client, CALL_SID, "ringing")

    call = call_row()
    assert call.status == "completed"
    assert call.duration_seconds == 42
    assert call.ended_at is not None
    (job,) = rows(BackgroundJob, BackgroundJob.kind == "call.summarize")
    assert job.payload == {"call_id": str(call.id)}


def test_a_status_for_an_unknown_call_is_acknowledged(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-status-unknown")

    response = _status(client, "CA" + "5" * 32, "completed")

    assert response.status_code == 200
    assert response.text == "ok"


def test_an_unrecognised_status_changes_nothing(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-status-weird")
    ring(client)

    _status(client, CALL_SID, "sparkling")

    assert call_row().status == "connected"


def test_a_status_without_a_call_sid_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-status-nosid")

    response = post_signed(client, STATUS, {"CallStatus": "completed"})

    assert response.status_code == 400


def test_a_status_with_a_bad_signature_is_refused(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-status-badsig")
    ring(client)

    response = _status(client, CALL_SID, "completed", token=WRONG_TOKEN)

    assert response.status_code == 403
    assert call_row().status == "connected"


def test_a_status_for_a_workspace_without_twilio_is_unavailable(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-status-noconn")
    seed.call(owner["tenant_id"], status="connected", call_sid=CALL_SID)

    response = _status(client, CALL_SID, "completed")

    assert response.status_code == 503


def test_a_call_sid_held_by_two_workspaces_is_refused_as_ambiguous(client: TestClient, seed: Seed) -> None:
    first = seed.owner("acme-status-amb-a")
    second = seed.owner("acme-status-amb-b")
    seed.call(first["tenant_id"], status="connected", call_sid=CALL_SID)
    seed.call(second["tenant_id"], status="connected", call_sid=CALL_SID)

    response = _status(client, CALL_SID, "completed")

    assert response.status_code == 409


# --- recording callbacks -------------------------------------------------------


def _recording(client: TestClient, sid: str, status: str, *, token: str = TOKEN):
    params = {
        "CallSid": sid,
        "RecordingStatus": status,
        "RecordingSid": RECORDING_SID,
        "RecordingUrl": RECORDING_URL,
        "RecordingDuration": "12",
    }
    return post_signed(client, RECORDING, params, token=token)


def test_a_finished_recording_is_stored_by_reference_for_authenticated_playback(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-done", recording=True)
    ring(client)

    response = _recording(client, CALL_SID, "completed")

    assert response.status_code == 200
    call = call_row()
    assert call.recording_url == RECORDING_URL + ".mp3"
    assert call.recording_duration == 12
    assert call.call_metadata["recording_status"] == "completed"
    assert call.call_metadata["recording_sid"] == RECORDING_SID


def test_a_failed_recording_is_marked_as_failed(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-failed", recording=True)
    ring(client)

    _recording(client, CALL_SID, "failed")

    call = call_row()
    assert call.recording_url is None
    assert call.call_metadata["recording_status"] == "failed"


def test_other_recording_states_are_ignored(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-progress", recording=True)
    ring(client)

    response = _recording(client, CALL_SID, "in-progress")

    assert response.status_code == 200
    assert call_row().recording_url is None


def test_recording_callbacks_for_unknown_calls_are_acknowledged(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-unknown")

    response = _recording(client, "CA" + "6" * 32, "completed")

    assert response.status_code == 200
    assert response.text == "ok"


def test_a_recording_callback_without_a_call_sid_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-nosid")

    response = post_signed(client, RECORDING, {"RecordingStatus": "completed"})

    assert response.status_code == 400


def test_a_recording_callback_with_a_bad_signature_is_refused(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-rec-badsig")
    ring(client)

    response = _recording(client, CALL_SID, "completed", token=WRONG_TOKEN)

    assert response.status_code == 403
    assert call_row().recording_url is None


# --- outbound answers ----------------------------------------------------------


def _outbound_call(seed: Seed, tenant_id: UUID, number_id, *, call_sid: str | None = None, direction: str = "outbound"):
    return seed.call(
        tenant_id,
        status="ringing",
        call_sid=call_sid,
        direction=direction,
        phone_number_id=number_id,
        call_metadata={"purpose": "Confirm your visit", "turns": 0, "recording_status": "not_requested"},
    )


def test_an_answered_outbound_call_binds_its_sid_and_states_its_purpose(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-out-answer")
    call_id = _outbound_call(seed, owner["tenant_id"], number_id_for(owner))

    response = post_signed(client, f"{VOICE}?call_id={call_id}", {"CallSid": CALL_SID, "To": "+15550123"})

    assert response.status_code == 200
    assert "Confirm your visit" in xml(response.text).find("Gather/Say").text
    (call,) = rows(Call, Call.id == call_id)
    assert call.call_sid == CALL_SID


def test_an_outbound_answer_with_another_calls_sid_is_refused(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-out-sid")
    call_id = _outbound_call(seed, owner["tenant_id"], number_id_for(owner), call_sid=CALL_SID)

    response = post_signed(client, f"{VOICE}?call_id={call_id}", {"CallSid": "CA" + "2" * 32})

    assert response.status_code == 403


def test_an_inbound_call_cannot_be_answered_through_the_outbound_path(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-out-inbound")
    call_id = _outbound_call(seed, owner["tenant_id"], number_id_for(owner), call_sid=CALL_SID, direction="inbound")

    response = post_signed(client, f"{VOICE}?call_id={call_id}", {"CallSid": CALL_SID})

    assert response.status_code == 404


def test_an_unknown_outbound_call_is_not_found(client: TestClient, seed: Seed) -> None:
    workspace(client, seed, "acme-out-unknown")

    response = post_signed(client, f"{VOICE}?call_id={uuid4()}", {"CallSid": CALL_SID})

    assert response.status_code == 404


def test_an_outbound_call_whose_number_is_gone_is_ended_politely(client: TestClient, seed: Seed) -> None:
    owner = workspace(client, seed, "acme-out-gone")
    call_id = _outbound_call(seed, owner["tenant_id"], None)

    response = post_signed(client, f"{VOICE}?call_id={call_id}", {"CallSid": CALL_SID})

    assert say_texts(response.text) == ["Sorry, this call cannot continue."]


def test_an_outbound_answer_starts_the_recording_when_the_number_records(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = workspace(client, seed, "acme-out-rec", recording=True)
    provider = FakeTwilio()
    provider.install(monkeypatch, receptionist_flow)
    call_id = _outbound_call(seed, owner["tenant_id"], number_id_for(owner))

    post_signed(client, f"{VOICE}?call_id={call_id}", {"CallSid": CALL_SID})

    assert provider.recordings_started == [(CALL_SID, f"{PUBLIC}/api/v1/telephony/twilio/recording")]
    (call,) = rows(Call, Call.id == call_id)
    assert call.call_metadata["recording_status"] == "in_progress"
