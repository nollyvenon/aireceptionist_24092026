"""Twilio messaging webhooks: signed requests only, one record per message, and consent keywords."""

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.models.models import ConsentChannelEnum, ConsentStatusEnum, Contact, ContactConsent, Conversation, Message
from app.services import messaging
from app.services.clock import utc_now
from app.services.consent import record_consent
from app.config import settings
from tests.support import Seed, connect_twilio, rows, run_db
from tests.messaging_fakes import RecordingChannel

PUBLIC = "https://voice.voicedesk.test"
TOKEN = "f" * 32
WRONG_TOKEN = "0" * 32
INBOUND = "/api/v1/messaging/twilio/inbound"
STATUS = "/api/v1/messaging/twilio/status"
OUR_NUMBER = "+15550100"


def _post(client: TestClient, path: str, params: dict, *, token: str = TOKEN):
    signature = RequestValidator(token).compute_signature(PUBLIC + path, params)
    return client.post(path, data=params, headers={"X-Twilio-Signature": signature})


def _tenant_setup(client: TestClient, seed: Seed, slug: str) -> dict:
    owner = seed.owner(slug)
    connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], OUR_NUMBER)
    return owner


def _sms(sid: str, body: str, sender: str = "+15550123") -> dict:
    return {"To": OUR_NUMBER, "From": sender, "Body": body, "MessageSid": sid}


def test_an_inbound_text_is_stored_and_a_new_sender_becomes_a_contact(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-in")

    response = _post(client, INBOUND, _sms("SMhook1", "Do you have openings?"))

    assert response.status_code == 200
    assert "<Response/>" in response.text
    contacts = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert [c.phone for c in contacts] == ["+15550123"]
    assert contacts[0].source == "sms"
    conversation = rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0]
    assert conversation.unread_count == 1
    stored = rows(Message, Message.provider_message_id == "SMhook1")[0]
    assert stored.body == "Do you have openings?"
    assert stored.direction == "inbound"


def test_a_redelivered_text_is_stored_once(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-dup")

    _post(client, INBOUND, _sms("SMhook2", "Hello"))
    _post(client, INBOUND, _sms("SMhook2", "Hello"))

    assert len(rows(Message, Message.tenant_id == owner["tenant_id"])) == 1
    assert rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0].unread_count == 1


def test_stop_withdraws_sms_consent_and_start_restores_it(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-stop")
    _post(client, INBOUND, _sms("SMhook3", "Hello"))
    contact = rows(Contact, Contact.tenant_id == owner["tenant_id"])[0]

    _post(client, INBOUND, _sms("SMhook4", "stop"))
    after_stop = rows(ContactConsent, ContactConsent.contact_id == contact.id)
    _post(client, INBOUND, _sms("SMhook5", "START"))
    after_start = rows(ContactConsent, ContactConsent.contact_id == contact.id)

    assert [c.status for c in after_stop] == ["revoked"]
    assert after_stop[0].source == "sms_keyword"
    assert sorted(c.status for c in after_start) == ["granted", "revoked"]


def test_a_stop_inside_a_longer_message_is_not_an_opt_out(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-stop-long")

    _post(client, INBOUND, _sms("SMhook6", "Please stop sending me so many offers"))

    assert rows(ContactConsent, ContactConsent.tenant_id == owner["tenant_id"]) == []


def test_an_inbound_text_with_a_bad_signature_is_refused_and_stores_nothing(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-bad")

    response = _post(client, INBOUND, _sms("SMhook7", "Hello"), token=WRONG_TOKEN)

    assert response.status_code == 403
    assert rows(Message, Message.tenant_id == owner["tenant_id"]) == []


def test_an_inbound_text_without_a_signature_is_refused(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-nosig")

    response = client.post(INBOUND, data=_sms("SMhook8", "Hello"))

    assert response.status_code == 403


def test_a_text_to_an_unknown_number_is_not_found(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-unknown")
    params = _sms("SMhook9", "Hello") | {"To": "+15559999"}

    assert _post(client, INBOUND, params).status_code == 404


def test_an_inbound_text_without_a_message_sid_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-nosid")
    params = {"To": OUR_NUMBER, "From": "+15550123", "Body": "Hello"}

    assert _post(client, INBOUND, params).status_code == 400


def test_an_inbound_text_from_an_invalid_number_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-badfrom")

    response = _post(client, INBOUND, _sms("SMhook10", "Hello", sender="not-a-number"))

    assert response.status_code == 400
    assert rows(Message, Message.tenant_id == owner["tenant_id"]) == []


def test_an_inbound_text_is_refused_when_twilio_is_not_connected(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-hook-notwilio")
    seed.phone_number(owner["tenant_id"], OUR_NUMBER)

    response = _post(client, INBOUND, _sms("SMhook11", "Hello"))

    assert response.status_code == 503


def test_a_delivery_report_moves_the_message_forward(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-status")
    _outbound_setup(client, owner, monkeypatch)
    sid = _outbound_sid(owner)

    first = _post(client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": sid, "MessageStatus": "delivered"})
    stale = _post(client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": sid, "MessageStatus": "sent"})
    late_failure = _post(client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": sid, "MessageStatus": "undelivered"})

    assert first.status_code == 204
    assert stale.status_code == 204
    assert late_failure.status_code == 204
    assert rows(Message, Message.provider_message_id == sid)[0].status == "delivered"


def test_a_failed_delivery_report_marks_the_message_failed(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-failed")
    _outbound_setup(client, owner, monkeypatch)
    sid = _outbound_sid(owner)

    _post(client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": sid, "MessageStatus": "failed"})

    assert rows(Message, Message.provider_message_id == sid)[0].status == "failed"


def test_a_status_report_for_an_unknown_message_or_state_changes_nothing(client: TestClient, seed: Seed) -> None:
    owner = _tenant_setup(client, seed, "acme-hook-unknown-status")

    unknown_message = _post(
        client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": "SMnone", "MessageStatus": "delivered"}
    )
    unknown_state = _post(
        client, STATUS, {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": "SMnone", "MessageStatus": "teleported"}
    )

    assert unknown_message.status_code == 204
    assert unknown_state.status_code == 204
    assert rows(Message, Message.tenant_id == owner["tenant_id"]) == []


def test_a_status_report_with_a_bad_signature_is_refused(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-status-bad")

    response = _post(
        client,
        STATUS,
        {"From": OUR_NUMBER, "To": "+15550123", "MessageSid": "SMx", "MessageStatus": "delivered"},
        token=WRONG_TOKEN,
    )

    assert response.status_code == 403


def test_a_status_report_missing_fields_is_a_bad_request(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-status-missing")

    response = _post(client, STATUS, {"From": OUR_NUMBER, "To": "+15550123"})

    assert response.status_code == 400


def test_a_status_report_for_an_unknown_number_is_not_found(client: TestClient, seed: Seed) -> None:
    _tenant_setup(client, seed, "acme-hook-status-unknown")

    response = _post(client, STATUS, {"From": "+15559999", "To": "+15550123", "MessageSid": "SMx", "MessageStatus": "delivered"})

    assert response.status_code == 404


def test_the_webhooks_are_closed_when_messaging_is_disabled(client: TestClient, seed: Seed, monkeypatch) -> None:
    _tenant_setup(client, seed, "acme-hook-gate")
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)

    assert _post(client, INBOUND, _sms("SMgate", "Hello")).status_code == 404


def _outbound_setup(client: TestClient, owner: dict, monkeypatch) -> None:
    """Create one outbound text with a provider id, the way a reply to a consenting contact would."""
    _post(client, INBOUND, _sms("SMsetup", "Hello"))
    contact = rows(Contact, Contact.tenant_id == owner["tenant_id"])[0]
    provider = RecordingChannel()

    async def build(db, tenant_id, channel_name):
        return provider

    monkeypatch.setattr(messaging, "build_channel", build)

    async def work(db):
        await record_consent(
            db,
            tenant_id=owner["tenant_id"],
            contact_id=contact.id,
            channel=ConsentChannelEnum.SMS,
            status=ConsentStatusEnum.GRANTED,
            source="web form",
            evidence=None,
            recorded_by_user_id=None,
        )
        await messaging.send_message(
            db,
            tenant_id=owner["tenant_id"],
            contact=contact,
            channel="sms",
            body="Your appointment is confirmed",
            moment=utc_now(),
        )
        await db.commit()

    run_db(work)


def _outbound_sid(owner: dict) -> str:
    return rows(Message, Message.tenant_id == owner["tenant_id"], Message.direction == "outbound")[0].provider_message_id
