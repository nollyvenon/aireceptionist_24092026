"""Unit tests for the Twilio SMS service. The Twilio client is replaced so no network call is made."""

import asyncio
from types import SimpleNamespace

import pytest

from app.services import sms_service as sms_module
from app.services.sms_service import SMSService


class FakeMessages:
    def __init__(self, error: Exception | None = None):
        self.error = error
        self.calls: list[dict] = []

    def create(self, **kwargs):
        self.calls.append(kwargs)
        if self.error is not None:
            raise self.error
        return SimpleNamespace(sid="SM123")


@pytest.fixture
def service(monkeypatch) -> SMSService:
    monkeypatch.setattr(sms_module.settings, "TWILIO_PHONE_NUMBER", "+15550001111", raising=False)
    svc = SMSService()
    svc.client = SimpleNamespace(messages=FakeMessages())
    return svc


def test_send_sms_returns_true_and_sends_from_the_configured_number(service):
    assert asyncio.run(service.send_sms("+15550002222", "Hello")) is True

    assert service.client.messages.calls == [
        {"body": "Hello", "from_": "+15550001111", "to": "+15550002222"}
    ]


def test_send_sms_returns_false_when_the_provider_fails(service):
    service.client.messages = FakeMessages(error=RuntimeError("provider down"))

    assert asyncio.run(service.send_sms("+15550002222", "Hello")) is False


def test_appointment_reminder_names_the_appointment_and_time(service):
    assert asyncio.run(service.send_appointment_reminder("+15550002222", "Dental check", "3pm")) is True

    body = service.client.messages.calls[-1]["body"]
    assert body == "Reminder: Dental check at 3pm. Reply CONFIRM to confirm or CANCEL to cancel."


def test_verification_code_is_sent_in_the_message(service):
    assert asyncio.run(service.send_verification_code("+15550002222", "482913")) is True

    assert service.client.messages.calls[-1]["body"] == "Your VoiceDesk verification code is: 482913"


def test_lead_notification_includes_name_and_phone(service):
    assert asyncio.run(service.send_lead_notification("+15550002222", "Ada Lovelace", "+15553334444")) is True

    assert service.client.messages.calls[-1]["body"] == (
        "New lead: Ada Lovelace (+15553334444). Check your dashboard for details."
    )


def test_call_summary_is_sent_in_full_when_short(service):
    summary = "Caller asked about Friday availability."

    assert asyncio.run(service.send_call_summary("+15550002222", summary)) is True

    assert service.client.messages.calls[-1]["body"] == f"Call Summary: {summary}"


def test_call_summary_is_truncated_to_160_characters(service):
    summary = "x" * 300

    assert asyncio.run(service.send_call_summary("+15550002222", summary)) is True

    assert service.client.messages.calls[-1]["body"] == f"Call Summary: {'x' * 160}"


def test_helpers_return_false_when_sending_fails(service):
    service.client.messages = FakeMessages(error=RuntimeError("blocked"))

    assert asyncio.run(service.send_verification_code("+15550002222", "111111")) is False
    assert asyncio.run(service.send_call_summary("+15550002222", "summary")) is False
