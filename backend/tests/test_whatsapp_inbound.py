"""WhatsApp through the Twilio webhooks: inbound messages are filed as WhatsApp, not SMS, and keywords change WhatsApp consent only."""

from fastapi.testclient import TestClient
from twilio.request_validator import RequestValidator

from app.config import settings
from app.models.models import ConsentChannelEnum, ConsentStatusEnum, Contact, ContactConsent, Conversation, Message
from app.services import messaging
from app.services.clock import utc_now
from app.services.consent import record_consent
from tests.messaging_fakes import RecordingChannel
from tests.support import Seed, connect_twilio, rows, run_db

PUBLIC = "https://voice.voicedesk.test"
TOKEN = "f" * 32
INBOUND = "/api/v1/messaging/twilio/inbound"
STATUS = "/api/v1/messaging/twilio/status"
OUR_NUMBER = "whatsapp:+15550100"
THEIR_NUMBER = "whatsapp:+15550401"


def _post(client: TestClient, path: str, params: dict):
    signature = RequestValidator(TOKEN).compute_signature(PUBLIC + path, params)
    return client.post(path, data=params, headers={"X-Twilio-Signature": signature})


def _setup(client: TestClient, seed: Seed, slug: str) -> dict:
    owner = seed.owner(slug)
    connect_twilio(client, owner, auth_token=TOKEN)
    seed.phone_number(owner["tenant_id"], "+15550100")
    return owner


def _whatsapp(sid: str, body: str) -> dict:
    return {"To": OUR_NUMBER, "From": THEIR_NUMBER, "Body": body, "MessageSid": sid}


def test_an_inbound_whatsapp_message_is_filed_as_whatsapp(client: TestClient, seed: Seed, monkeypatch) -> None:
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", True)
    owner = _setup(client, seed, "acme-wa-in")

    response = _post(client, INBOUND, _whatsapp("WAin1", "Hi, do you have Saturday slots?"))

    assert response.status_code == 200, response.text
    stored = rows(Message, Message.provider_message_id == "WAin1")[0]
    assert stored.channel == "whatsapp"
    assert stored.direction == "inbound"
    conversation = rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0]
    assert conversation.channel == "whatsapp"
    contact = rows(Contact, Contact.tenant_id == owner["tenant_id"])[0]
    assert contact.phone == "+15550401"
    assert contact.source == "whatsapp"


def test_a_whatsapp_stop_withdraws_whatsapp_consent_and_leaves_sms_alone(client: TestClient, seed: Seed, monkeypatch) -> None:
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", True)
    owner = _setup(client, seed, "acme-wa-stop")
    _post(client, INBOUND, _whatsapp("WAin2", "Hello"))
    contact = rows(Contact, Contact.tenant_id == owner["tenant_id"])[0]

    _post(client, INBOUND, _whatsapp("WAin3", "STOP"))

    consents = rows(ContactConsent, ContactConsent.contact_id == contact.id)
    assert [(c.channel, c.status, c.source) for c in consents] == [("whatsapp", "revoked", "whatsapp_keyword")]


def test_a_whatsapp_start_restores_whatsapp_consent(client: TestClient, seed: Seed, monkeypatch) -> None:
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", True)
    owner = _setup(client, seed, "acme-wa-start")
    _post(client, INBOUND, _whatsapp("WAin4", "Hello"))
    contact = rows(Contact, Contact.tenant_id == owner["tenant_id"])[0]
    _post(client, INBOUND, _whatsapp("WAin5", "STOP"))

    _post(client, INBOUND, _whatsapp("WAin6", "START"))

    statuses = sorted(c.status for c in rows(ContactConsent, ContactConsent.contact_id == contact.id))
    assert statuses == ["granted", "revoked"]


def test_a_redelivered_whatsapp_message_is_stored_once(client: TestClient, seed: Seed, monkeypatch) -> None:
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", True)
    owner = _setup(client, seed, "acme-wa-dup")

    _post(client, INBOUND, _whatsapp("WAin7", "Hello"))
    _post(client, INBOUND, _whatsapp("WAin7", "Hello"))

    assert len(rows(Message, Message.tenant_id == owner["tenant_id"])) == 1


def test_a_whatsapp_delivery_report_moves_the_message_forward(client: TestClient, seed: Seed, monkeypatch) -> None:
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", True)
    owner = _setup(client, seed, "acme-wa-status")
    _post(client, INBOUND, _whatsapp("WAin8", "Hello"))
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
            channel=ConsentChannelEnum.WHATSAPP,
            status=ConsentStatusEnum.GRANTED,
            source="web form",
            evidence=None,
            recorded_by_user_id=None,
        )
        await messaging.send_message(
            db,
            tenant_id=owner["tenant_id"],
            contact=contact,
            channel="whatsapp",
            body="Your booking is confirmed",
            moment=utc_now(),
        )
        await db.commit()

    run_db(work)
    sent = rows(Message, Message.tenant_id == owner["tenant_id"], Message.direction == "outbound")[0]

    response = _post(
        client,
        STATUS,
        {"From": OUR_NUMBER, "To": THEIR_NUMBER, "MessageSid": sent.provider_message_id, "MessageStatus": "read"},
    )

    assert response.status_code == 204
    assert rows(Message, Message.id == sent.id)[0].status == "read"
