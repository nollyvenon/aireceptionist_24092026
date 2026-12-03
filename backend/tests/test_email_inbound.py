"""Inbound email replies: signed requests only, filed under the right workspace and contact, stored once."""

import hashlib
import hmac
import json

from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Contact, ContactConsent, Conversation, Message
from tests.support import Seed, rows

INBOUND = "/api/v1/messaging/email/inbound"
SECRET = "inbound-test-secret-0123456789abcdef"
DOMAIN = "inbound.voicedesk.test"


def _configure(monkeypatch) -> None:
    monkeypatch.setattr(settings, "EMAIL_INBOUND_SECRET", SECRET)
    monkeypatch.setattr(settings, "EMAIL_INBOUND_DOMAIN", DOMAIN)


def _payload(slug: str = "acme-mail", **overrides) -> dict:
    payload = {
        "from": "Ada Client <ada@example.com>",
        "to": f"{slug}@{DOMAIN}",
        "subject": "Re: Your quote",
        "text": "Yes, let's go ahead.",
        "message_id": "<abc123@example.com>",
    }
    payload.update(overrides)
    return payload


def _sign(raw: bytes, secret: str = SECRET) -> str:
    return hmac.new(secret.encode("utf-8"), raw, hashlib.sha256).hexdigest()


def _post(client: TestClient, payload, *, secret: str = SECRET, signature: str | None = None):
    raw = payload if isinstance(payload, bytes) else json.dumps(payload).encode("utf-8")
    headers = {"Content-Type": "application/json"}
    headers["X-Signature"] = signature if signature is not None else _sign(raw, secret)
    return client.post(INBOUND, content=raw, headers=headers)


def test_inbound_email_is_refused_when_it_is_not_configured(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail")
    monkeypatch.setattr(settings, "EMAIL_INBOUND_SECRET", "")
    monkeypatch.setattr(settings, "EMAIL_INBOUND_DOMAIN", DOMAIN)

    assert _post(client, _payload()).status_code == 503


def test_inbound_email_is_refused_without_an_inbound_domain(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-nodomain")
    monkeypatch.setattr(settings, "EMAIL_INBOUND_SECRET", SECRET)
    monkeypatch.setattr(settings, "EMAIL_INBOUND_DOMAIN", "")

    assert _post(client, _payload("acme-mail-nodomain")).status_code == 503


def test_an_unsigned_or_wrongly_signed_email_is_refused_and_stores_nothing(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-sig")
    _configure(monkeypatch)

    wrong = _post(client, _payload("acme-mail-sig"), secret="not-the-secret-value-0123456789")
    missing = _post(client, _payload("acme-mail-sig"), signature="")

    assert wrong.status_code == 403
    assert missing.status_code == 403
    assert rows(Message, Message.tenant_id == owner["tenant_id"]) == []


def test_a_body_that_is_not_json_is_a_bad_request(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-json")
    _configure(monkeypatch)

    response = _post(client, b"this is not json")

    assert response.status_code == 400


def test_a_json_body_that_is_not_an_object_is_a_bad_request(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-list")
    _configure(monkeypatch)

    assert _post(client, b"[1, 2, 3]").status_code == 400


def test_a_field_that_is_not_text_is_a_bad_request(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-types")
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-types", subject=42))

    assert response.status_code == 400
    assert "subject" in response.json()["detail"]


def test_mail_to_another_domain_is_not_found(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-domain")
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-domain", to="acme-mail-domain@elsewhere.test"))

    assert response.status_code == 404


def test_mail_to_an_unknown_workspace_is_not_found(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-known")
    _configure(monkeypatch)

    assert _post(client, _payload("nobody-here")).status_code == 404


def test_mail_to_a_deactivated_workspace_is_not_found(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-off")
    seed.set_tenant_active(owner["tenant_id"], False)
    _configure(monkeypatch)

    assert _post(client, _payload("acme-mail-off")).status_code == 404


def test_a_reply_from_a_known_address_is_filed_under_that_contact(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-known-contact")
    headers = Seed.headers(owner["access_token"])
    contact = client.post(
        "/api/v1/contacts", json={"first_name": "Ada", "email": "ada@example.com"}, headers=headers
    ).json()
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-known-contact"))

    assert response.status_code == 204, response.text
    conversation = rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0]
    assert str(conversation.contact_id) == contact["id"]
    assert conversation.channel == "email"
    assert conversation.unread_count == 1
    stored = rows(Message, Message.provider_message_id == "<abc123@example.com>")[0]
    assert stored.direction == "inbound"
    assert stored.channel == "email"
    assert stored.subject == "Re: Your quote"
    assert stored.body == "Yes, let's go ahead."
    assert len(rows(Contact, Contact.tenant_id == owner["tenant_id"])) == 1


def test_the_sender_address_matches_a_contact_regardless_of_case(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-case")
    headers = Seed.headers(owner["access_token"])
    client.post("/api/v1/contacts", json={"first_name": "Ada", "email": "ada@example.com"}, headers=headers)
    _configure(monkeypatch)

    _post(client, _payload("acme-mail-case", **{"from": "ADA@Example.COM"}))

    assert len(rows(Contact, Contact.tenant_id == owner["tenant_id"])) == 1


def test_an_unknown_sender_becomes_an_email_contact(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-new")
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-new", **{"from": "newlead@example.org"}))

    assert response.status_code == 204
    contacts = rows(Contact, Contact.tenant_id == owner["tenant_id"])
    assert [(c.email, c.first_name, c.source) for c in contacts] == [("newlead@example.org", "newlead", "email")]


def test_a_reply_does_not_change_consent(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-consent")
    _configure(monkeypatch)

    _post(client, _payload("acme-mail-consent", text="STOP"))

    assert rows(ContactConsent, ContactConsent.tenant_id == owner["tenant_id"]) == []


def test_a_message_id_already_stored_is_not_stored_twice(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-dup")
    _configure(monkeypatch)

    _post(client, _payload("acme-mail-dup"))
    second = _post(client, _payload("acme-mail-dup"))

    assert second.status_code == 204
    assert len(rows(Message, Message.tenant_id == owner["tenant_id"])) == 1
    assert rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0].unread_count == 1


def test_a_reply_without_a_message_id_is_a_bad_request(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-noid")
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-noid", message_id="   "))

    assert response.status_code == 400
    assert rows(Message, Message.tenant_id == owner["tenant_id"]) == []


def test_a_sender_that_is_not_an_address_is_a_bad_request(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-badfrom")
    _configure(monkeypatch)

    for bad in ("not-an-address", "two words@example.com", "ada@localhost"):
        assert _post(client, _payload("acme-mail-badfrom", **{"from": bad})).status_code == 400


def test_a_reply_with_no_text_is_stored_with_a_placeholder(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-empty")
    _configure(monkeypatch)

    response = _post(client, _payload("acme-mail-empty", text=None, subject=None))

    assert response.status_code == 204
    stored = rows(Message, Message.tenant_id == owner["tenant_id"])[0]
    assert stored.body == "(no text)"
    assert stored.subject is None


def test_a_long_subject_is_cut_to_the_stored_length(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-long")
    _configure(monkeypatch)

    _post(client, _payload("acme-mail-long", subject="s" * 400))

    assert len(rows(Message, Message.tenant_id == owner["tenant_id"])[0].subject) == 255


def test_a_reply_reopens_a_closed_conversation(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-mail-reopen")
    headers = Seed.headers(owner["access_token"])
    client.post("/api/v1/contacts", json={"first_name": "Ada", "email": "ada@example.com"}, headers=headers)
    _configure(monkeypatch)
    _post(client, _payload("acme-mail-reopen", message_id="<first@example.com>"))
    conversation = rows(Conversation, Conversation.tenant_id == owner["tenant_id"])[0]
    client.patch(f"/api/v1/conversations/{conversation.id}", json={"status": "closed"}, headers=headers)

    _post(client, _payload("acme-mail-reopen", message_id="<second@example.com>"))

    assert rows(Conversation, Conversation.id == conversation.id)[0].status == "open"


def test_the_email_webhook_is_closed_when_messaging_is_disabled(client: TestClient, seed: Seed, monkeypatch) -> None:
    seed.owner("acme-mail-gate")
    _configure(monkeypatch)
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)

    assert _post(client, _payload("acme-mail-gate")).status_code == 404
