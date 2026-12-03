"""Channel adapters and send rules, tested without a network: recorded SMTP and Twilio fakes."""

import asyncio
import smtplib
from types import SimpleNamespace
from uuid import uuid4

import pytest

from app.models.models import ConsentStatusEnum, Contact, MessageStatusEnum
from app.services import channels
from app.services.channels import ChannelError, EmailChannel, TwilioMessageChannel, build_channel
from app.services.messaging import consent_keyword, next_status
from app.services.messaging_policy import recipient_address
from app.services.provider_errors import ProviderNotConfiguredError
from tests.support import connect_twilio, run_db


class RecordingSMTP:
    """Stands in for smtplib.SMTP and records the conversation with the server."""

    failure: Exception | None = None
    instances: list["RecordingSMTP"] = []

    def __init__(self, host, port, timeout):
        self.host, self.port, self.timeout = host, port, timeout
        self.calls: list[tuple] = []
        RecordingSMTP.instances.append(self)

    def __enter__(self):
        return self

    def __exit__(self, *exc):
        return False

    def starttls(self):
        self.calls.append(("starttls",))

    def login(self, user, password):
        self.calls.append(("login", user))

    def send_message(self, message):
        if RecordingSMTP.failure is not None:
            raise RecordingSMTP.failure
        self.calls.append(("send", message["To"], message["Message-ID"]))


@pytest.fixture(autouse=True)
def _reset_smtp():
    RecordingSMTP.failure = None
    RecordingSMTP.instances = []
    yield


def _contact(**values) -> Contact:
    base = {"first_name": "Ada", "phone": None, "email": None}
    base.update(values)
    return Contact(**base)


def test_email_is_sent_over_starttls_with_login_and_a_message_id() -> None:
    channel = EmailChannel(
        host="smtp.example.test", port=587, username="desk@example.test", password="pw",
        sender="desk@example.test", smtp_factory=RecordingSMTP,
    )

    result = channel.send("ada@example.test", "Hello", "Your visit is confirmed")

    server = RecordingSMTP.instances[0]
    assert server.calls[0] == ("starttls",)
    assert server.calls[1] == ("login", "desk@example.test")
    assert server.calls[2][0] == "send"
    assert server.calls[2][2] == result.provider_message_id
    assert result.provider_message_id.startswith("<") and result.provider_message_id.endswith(">")


def test_email_without_login_skips_authentication() -> None:
    channel = EmailChannel(
        host="smtp.example.test", port=25, username="", password="",
        sender="desk@example.test", smtp_factory=RecordingSMTP,
    )

    channel.send("ada@example.test", "Hello", "Subject")

    assert all(call[0] != "login" for call in RecordingSMTP.instances[0].calls)


def test_an_email_refused_by_the_server_is_a_channel_error() -> None:
    RecordingSMTP.failure = smtplib.SMTPRecipientsRefused({"ada@example.test": (550, b"no")})
    channel = EmailChannel(
        host="smtp.example.test", port=587, username="", password="",
        sender="desk@example.test", smtp_factory=RecordingSMTP,
    )

    with pytest.raises(ChannelError, match="mail server did not accept"):
        channel.send("ada@example.test", "Hello", "Subject")


def test_an_unreachable_mail_server_is_a_channel_error() -> None:
    def unreachable(host, port, timeout):
        raise OSError("connection refused")

    channel = EmailChannel(
        host="smtp.example.test", port=587, username="", password="",
        sender="desk@example.test", smtp_factory=unreachable,
    )

    with pytest.raises(ChannelError):
        channel.send("ada@example.test", "Hello", "Subject")


def test_an_email_without_a_subject_is_refused_before_connecting() -> None:
    channel = EmailChannel(
        host="smtp.example.test", port=587, username="", password="",
        sender="desk@example.test", smtp_factory=RecordingSMTP,
    )

    with pytest.raises(ChannelError, match="subject"):
        channel.send("ada@example.test", "Hello", None)
    assert RecordingSMTP.instances == []


def test_a_sender_without_a_domain_gets_a_message_id_without_one() -> None:
    channel = EmailChannel(
        host="smtp.example.test", port=587, username="", password="",
        sender="localsender", smtp_factory=RecordingSMTP,
    )

    result = channel.send("ada@example.test", "Hello", "Subject")

    assert result.provider_message_id


def test_sms_is_sent_from_the_tenant_number_with_a_status_callback() -> None:
    SENT.clear()
    channel = TwilioMessageChannel(
        twilio=SimpleNamespace(send_message=lambda *a, **k: _record(a, k)),
        from_number="+15550100",
        status_callback="https://voice.voicedesk.test/api/v1/messaging/twilio/status",
    )

    result = channel.send("+15550123", "Hi", None)

    assert result.provider_message_id == "SM-test"
    assert SENT[-1] == (
        ("+15550100", "+15550123", "Hi"),
        {"status_callback": "https://voice.voicedesk.test/api/v1/messaging/twilio/status"},
    )


SENT: list = []


def _record(args, kwargs):
    SENT.append((args, kwargs))
    return "SM-test"


def test_whatsapp_uses_the_whatsapp_address_prefix() -> None:
    SENT.clear()
    channel = TwilioMessageChannel(
        twilio=SimpleNamespace(send_message=lambda *a, **k: _record(a, k)),
        from_number="+15550100",
        status_callback="https://voice.voicedesk.test/cb",
        prefix="whatsapp:",
    )

    channel.send("+15550123", "Hi", None)

    assert SENT[-1][0] == ("whatsapp:+15550100", "whatsapp:+15550123", "Hi")


def test_a_twilio_failure_is_a_channel_error_and_a_missing_connection_passes_through() -> None:
    def refuse(*args, **kwargs):
        raise RuntimeError("21211 invalid To number")

    failing = TwilioMessageChannel(
        twilio=SimpleNamespace(send_message=refuse), from_number="+15550100", status_callback="https://x/cb"
    )
    with pytest.raises(ChannelError, match="Twilio did not accept"):
        failing.send("+15550123", "Hi", None)

    def disconnected(*args, **kwargs):
        raise ProviderNotConfiguredError("not connected")

    missing = TwilioMessageChannel(
        twilio=SimpleNamespace(send_message=disconnected), from_number="+15550100", status_callback="https://x/cb"
    )
    with pytest.raises(ProviderNotConfiguredError):
        missing.send("+15550123", "Hi", None)


def test_send_message_passes_the_recipient_sender_body_and_callback_to_twilio() -> None:
    from app.services.twilio_service import TwilioService

    class Messages:
        def __init__(self):
            self.created = []

        def create(self, **options):
            self.created.append(options)
            return SimpleNamespace(sid="SMabc")

    messages = Messages()
    client = SimpleNamespace(messages=messages)
    service = TwilioService(client=client)

    sid = service.send_message("+15550100", "+15550123", "Hi", status_callback="https://x/cb")

    assert sid == "SMabc"
    assert messages.created == [
        {"to": "+15550123", "from_": "+15550100", "body": "Hi", "status_callback": "https://x/cb"}
    ]


def test_twilio_message_send_without_credentials_is_not_configured() -> None:
    from app.services.twilio_service import TwilioService

    with pytest.raises(ProviderNotConfiguredError):
        TwilioService().send_message("+15550100", "+15550123", "Hi")


def test_a_twilio_api_error_is_logged_and_raised() -> None:
    from app.services.twilio_service import TwilioService

    class Messages:
        def create(self, **options):
            raise RuntimeError("upstream")

    with pytest.raises(RuntimeError):
        TwilioService(client=SimpleNamespace(messages=Messages())).send_message("+15550100", "+15550123", "Hi")


def test_build_channel_refuses_email_when_the_mail_server_is_not_configured(monkeypatch) -> None:
    monkeypatch.setattr(channels.settings, "SMTP_USER", "")

    with pytest.raises(ProviderNotConfiguredError, match="Email sending is not configured"):
        asyncio.run(build_channel(None, uuid4(), "email"))


def test_build_channel_refuses_an_unknown_channel() -> None:
    with pytest.raises(ProviderNotConfiguredError, match="Unknown channel"):
        asyncio.run(build_channel(None, uuid4(), "pigeon"))


def test_build_channel_needs_a_public_address_for_status_callbacks(monkeypatch) -> None:
    monkeypatch.setattr(channels.settings, "PUBLIC_BASE_URL", None)

    with pytest.raises(ProviderNotConfiguredError, match="PUBLIC_BASE_URL"):
        asyncio.run(build_channel(None, uuid4(), "sms"))


def test_recipient_address_is_the_right_field_for_each_channel() -> None:
    contact = _contact(phone="+1 (555) 010-0123", email="  ada@example.test ")

    assert recipient_address(contact, "sms") == "+15550100123"
    assert recipient_address(contact, "whatsapp") == "+15550100123"
    assert recipient_address(contact, "email") == "ada@example.test"
    assert recipient_address(_contact(email="   "), "email") is None
    assert recipient_address(_contact(phone="12"), "sms") is None
    assert recipient_address(contact, "pigeon") is None


def test_stop_and_start_keywords_are_recognised_whole_message_only() -> None:
    assert consent_keyword(" stop ") == (ConsentStatusEnum.REVOKED, "STOP")
    assert consent_keyword("UNSUBSCRIBE") == (ConsentStatusEnum.REVOKED, "UNSUBSCRIBE")
    assert consent_keyword("start") == (ConsentStatusEnum.GRANTED, "START")
    assert consent_keyword("please stop calling") is None


def test_delivery_states_only_move_forward() -> None:
    assert next_status(MessageStatusEnum.QUEUED, MessageStatusEnum.SENT) == MessageStatusEnum.SENT
    assert next_status(MessageStatusEnum.SENT, MessageStatusEnum.DELIVERED) == MessageStatusEnum.DELIVERED
    assert next_status(MessageStatusEnum.DELIVERED, MessageStatusEnum.SENT) == MessageStatusEnum.DELIVERED
    assert next_status(MessageStatusEnum.READ, MessageStatusEnum.DELIVERED) == MessageStatusEnum.READ
    assert next_status(MessageStatusEnum.SENT, MessageStatusEnum.FAILED) == MessageStatusEnum.FAILED
    assert next_status(MessageStatusEnum.DELIVERED, MessageStatusEnum.FAILED) == MessageStatusEnum.DELIVERED
    assert next_status(MessageStatusEnum.FAILED, MessageStatusEnum.DELIVERED) == MessageStatusEnum.FAILED

def test_build_channel_uses_the_workspace_twilio_account_and_its_active_number(client, seed) -> None:
    owner = seed.owner("acme-build-channel")
    connect_twilio(client, owner)
    seed.phone_number(owner["tenant_id"], "+15550100")

    async def work(db):
        return await build_channel(db, owner["tenant_id"], "whatsapp")

    adapter = run_db(work)

    assert isinstance(adapter, TwilioMessageChannel)
    assert adapter._from == "whatsapp:+15550100"
    assert adapter._prefix == "whatsapp:"


def test_build_channel_needs_an_active_number_before_texting(client, seed) -> None:
    owner = seed.owner("acme-build-channel-none")
    connect_twilio(client, owner)

    async def work(db):
        return await build_channel(db, owner["tenant_id"], "sms")

    with pytest.raises(ProviderNotConfiguredError, match="Add an active phone number"):
        run_db(work)


