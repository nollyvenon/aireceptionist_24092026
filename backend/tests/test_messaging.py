"""Messaging API tests: providers, message recording, templates, campaigns and history."""

from types import SimpleNamespace
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient

from app.api import messaging_routes
from app.models.message import Campaign, Message, MessageChannel, MessageStatus, MessageTemplate


def _auth(token: str) -> dict:
    return {"Authorization": f"Bearer {token}"}


class FakeTwilioMessages:
    def __init__(self, sid="SM123", fail=None):
        self.sent = []
        self.sid = sid
        self.fail = fail

    def create(self, body, from_, to):
        if self.fail:
            raise self.fail
        self.sent.append({"body": body, "from_": from_, "to": to})
        return SimpleNamespace(sid=self.sid)


@pytest.fixture
def twilio_configured(monkeypatch):
    messages = FakeTwilioMessages()
    client = SimpleNamespace(messages=messages)
    monkeypatch.setattr(messaging_routes.sms_service, "client", client)
    monkeypatch.setattr(messaging_routes.sms_service, "from_number", "+15550001111")
    return messages


@pytest.fixture
def twilio_unconfigured(monkeypatch):
    monkeypatch.setattr(messaging_routes.sms_service, "client", None)
    monkeypatch.setattr(messaging_routes.sms_service, "from_number", None)


class FakeSendGridResponse:
    status_code = 202
    headers = {"X-Message-Id": "sg-msg-1"}


class FakeSendGrid:
    def __init__(self, status_code=202, raise_exc=None):
        self.sent = []
        self.status_code = status_code
        self.raise_exc = raise_exc

    def send(self, message):
        if self.raise_exc:
            raise self.raise_exc
        self.sent.append(message)
        response = FakeSendGridResponse()
        response.status_code = self.status_code
        return response


@pytest.fixture
def sendgrid_configured(monkeypatch):
    sg = FakeSendGrid()
    monkeypatch.setattr(messaging_routes.email_service, "sg", sg)
    return sg


@pytest.fixture
def sendgrid_unconfigured(monkeypatch):
    monkeypatch.setattr(messaging_routes.email_service, "sg", None)


def _sms_payload(customer_id, body="Hello there"):
    return {"customer_id": str(customer_id), "channel": "sms", "recipient": "+15550002222", "body": body}


# --- SMS / WhatsApp ----------------------------------------------------------

def test_send_sms_success_records_sent_message(client: TestClient, test_token, test_customer, db, twilio_configured):
    response = client.post("/api/v1/messaging/sms/send", headers=_auth(test_token), json=_sms_payload(test_customer.id))

    assert response.status_code == 200
    body = response.json()
    assert body["status"] == "sent"
    assert body["external_message_id"] == "SM123"
    assert twilio_configured.sent == [
        {"body": "Hello there", "from_": "+15550001111", "to": "+15550002222"}
    ]
    stored = db.query(Message).filter(Message.id == body["message_id"]).one()
    assert stored.status == MessageStatus.SENT
    assert stored.channel == MessageChannel.SMS
    assert stored.external_message_id == "SM123"


def test_send_sms_unconfigured_fails_loudly_and_records_failure(
    client: TestClient, test_token, test_customer, db, twilio_unconfigured
):
    response = client.post("/api/v1/messaging/sms/send", headers=_auth(test_token), json=_sms_payload(test_customer.id))

    assert response.status_code == 503
    assert "Twilio is not configured" in response.json()["detail"]
    failed = db.query(Message).filter(Message.customer_id == test_customer.id).all()
    assert len(failed) == 1
    assert failed[0].status == MessageStatus.FAILED
    assert "Twilio is not configured" in failed[0].bounce_reason


def test_send_sms_provider_rejection_returns_502(client: TestClient, test_token, test_customer, db, monkeypatch):
    messages = FakeTwilioMessages(fail=RuntimeError("invalid 'to' number"))
    monkeypatch.setattr(messaging_routes.sms_service, "client", SimpleNamespace(messages=messages))
    monkeypatch.setattr(messaging_routes.sms_service, "from_number", "+15550001111")

    response = client.post("/api/v1/messaging/sms/send", headers=_auth(test_token), json=_sms_payload(test_customer.id))

    assert response.status_code == 502
    assert "invalid 'to' number" in response.json()["detail"]


def test_send_whatsapp_uses_whatsapp_addresses(client: TestClient, test_token, test_customer, twilio_configured):
    response = client.post(
        "/api/v1/messaging/whatsapp/send",
        headers=_auth(test_token),
        json={**_sms_payload(test_customer.id), "channel": "whatsapp"},
    )

    assert response.status_code == 200
    assert twilio_configured.sent[0]["from_"] == "whatsapp:+15550001111"
    assert twilio_configured.sent[0]["to"] == "whatsapp:+15550002222"


def test_send_sms_unknown_customer_returns_404(client: TestClient, test_token, twilio_configured):
    response = client.post(
        "/api/v1/messaging/sms/send",
        headers=_auth(test_token),
        json=_sms_payload(uuid4()),
    )
    assert response.status_code == 404
    assert twilio_configured.sent == []


# --- Email -------------------------------------------------------------------

def test_send_email_success(client: TestClient, test_token, test_customer, db, sendgrid_configured):
    response = client.post(
        "/api/v1/messaging/email/send",
        headers=_auth(test_token),
        json={
            "customer_id": str(test_customer.id),
            "channel": "email",
            "recipient": "guest@example.com",
            "subject": "Appointment Confirmation",
            "body": "Your appointment is confirmed",
        },
    )

    assert response.status_code == 200
    assert response.json()["external_message_id"] == "sg-msg-1"
    assert len(sendgrid_configured.sent) == 1
    stored = db.query(Message).filter(Message.id == response.json()["message_id"]).one()
    assert stored.channel == MessageChannel.EMAIL
    assert stored.status == MessageStatus.SENT


def test_send_email_requires_subject(client: TestClient, test_token, test_customer, sendgrid_configured):
    response = client.post(
        "/api/v1/messaging/email/send",
        headers=_auth(test_token),
        json={"channel": "email", "recipient": "guest@example.com", "body": "no subject"},
    )
    assert response.status_code == 422


def test_send_email_unconfigured_returns_503(client: TestClient, test_token, sendgrid_unconfigured):
    response = client.post(
        "/api/v1/messaging/email/send",
        headers=_auth(test_token),
        json={"channel": "email", "recipient": "guest@example.com", "subject": "Hi", "body": "Body"},
    )
    assert response.status_code == 503
    assert "SendGrid is not configured" in response.json()["detail"]


def test_send_email_rejected_by_sendgrid_returns_502(client: TestClient, test_token, monkeypatch):
    monkeypatch.setattr(messaging_routes.email_service, "sg", FakeSendGrid(status_code=400))
    response = client.post(
        "/api/v1/messaging/email/send",
        headers=_auth(test_token),
        json={"channel": "email", "recipient": "guest@example.com", "subject": "Hi", "body": "Body"},
    )
    assert response.status_code == 502
    assert "HTTP 400" in response.json()["detail"]


# --- Templates ---------------------------------------------------------------

def _create_template(client, token, **overrides):
    payload = {
        "name": "Welcome Template",
        "channel": "email",
        "description": "Welcome message for new customers",
        "subject": "Welcome",
        "body": "Welcome to {{company_name}}!",
        "variables": ["company_name"],
    }
    payload.update(overrides)
    return client.post("/api/v1/messaging/templates", headers=_auth(token), json=payload)


def test_create_template_returns_created_resource(client: TestClient, test_token):
    response = _create_template(client, test_token)

    assert response.status_code == 201
    body = response.json()
    assert body["name"] == "Welcome Template"
    assert body["channel"] == "email"
    assert body["variables"] == ["company_name"]
    assert body["is_active"] is True


def test_create_template_rejects_unknown_channel(client: TestClient, test_token):
    response = _create_template(client, test_token, channel="pigeon")
    assert response.status_code == 422
    assert "Unknown channel" in response.json()["detail"]


def test_list_templates_filters_by_channel(client: TestClient, test_token):
    _create_template(client, test_token, name="Email one", channel="email")
    _create_template(client, test_token, name="SMS one", channel="sms")

    response = client.get("/api/v1/messaging/templates?channel=sms", headers=_auth(test_token))

    assert response.status_code == 200
    names = [t["name"] for t in response.json()]
    assert names == ["SMS one"]


def test_get_update_delete_template_lifecycle(client: TestClient, test_token, db):
    created = _create_template(client, test_token).json()
    template_id = created["id"]

    fetched = client.get(f"/api/v1/messaging/templates/{template_id}", headers=_auth(test_token))
    assert fetched.status_code == 200
    assert fetched.json()["name"] == "Welcome Template"

    updated = client.put(
        f"/api/v1/messaging/templates/{template_id}",
        headers=_auth(test_token),
        json={"body": "Updated body"},
    )
    assert updated.status_code == 200
    assert updated.json()["body"] == "Updated body"
    assert updated.json()["name"] == "Welcome Template"

    deleted = client.delete(f"/api/v1/messaging/templates/{template_id}", headers=_auth(test_token))
    assert deleted.status_code == 204

    gone = client.get(f"/api/v1/messaging/templates/{template_id}", headers=_auth(test_token))
    assert gone.status_code == 404
    row = db.query(MessageTemplate).filter(MessageTemplate.id == template_id).one()
    assert row.is_active is False


def test_update_template_rejects_empty_body(client: TestClient, test_token):
    created = _create_template(client, test_token).json()
    response = client.put(
        f"/api/v1/messaging/templates/{created['id']}",
        headers=_auth(test_token),
        json={"body": ""},
    )
    assert response.status_code == 422


def test_template_access_is_scoped_to_organization(client: TestClient, test_token, db):
    from app.models.organization import Organization

    other_org = Organization(
        id=uuid4(),
        name="Other Organization",
        slug=f"other-org-{uuid4().hex[:8]}",
        email="other@org.com",
        phone="+1999999999",
        website="https://other.example",
        timezone="UTC",
        plan="professional",
        ai_enabled=True,
        voice_enabled=True,
        whatsapp_enabled=False,
        automation_enabled=True,
    )
    db.add(other_org)
    db.commit()
    foreign = MessageTemplate(
        id=uuid4(),
        organization_id=other_org.id,
        name="Foreign",
        channel=MessageChannel.EMAIL,
        body="secret",
        variables=[],
    )
    db.add(foreign)
    db.commit()

    response = client.get(f"/api/v1/messaging/templates/{foreign.id}", headers=_auth(test_token))
    assert response.status_code == 404


# --- Campaigns ---------------------------------------------------------------

def test_create_campaign_with_template(client: TestClient, test_token, db):
    template_id = _create_template(client, test_token).json()["id"]

    response = client.post(
        "/api/v1/messaging/campaigns",
        headers=_auth(test_token),
        json={
            "name": "Summer Promotion",
            "channel": "email",
            "template_id": template_id,
            "target_segment": "all",
            "scheduled_at": "2030-06-01T10:00:00",
        },
    )

    assert response.status_code == 201
    body = response.json()
    assert body["status"] == "draft"
    assert body["template_id"] == template_id
    stored = db.query(Campaign).filter(Campaign.id == body["id"]).one()
    assert stored.channel == MessageChannel.EMAIL


def test_create_campaign_rejects_unknown_template(client: TestClient, test_token):
    response = client.post(
        "/api/v1/messaging/campaigns",
        headers=_auth(test_token),
        json={"name": "Orphan", "channel": "sms", "template_id": str(uuid4())},
    )
    assert response.status_code == 404


def test_create_campaign_rejects_unknown_channel(client: TestClient, test_token):
    response = client.post(
        "/api/v1/messaging/campaigns",
        headers=_auth(test_token),
        json={"name": "Bad channel", "channel": "fax"},
    )
    assert response.status_code == 422


def test_list_campaigns_returns_created_campaigns(client: TestClient, test_token):
    client.post(
        "/api/v1/messaging/campaigns",
        headers=_auth(test_token),
        json={"name": "Listed", "channel": "sms"},
    )
    response = client.get("/api/v1/messaging/campaigns", headers=_auth(test_token))

    assert response.status_code == 200
    assert [c["name"] for c in response.json()] == ["Listed"]


# --- History -----------------------------------------------------------------

def test_message_history_lists_customer_messages(client: TestClient, test_token, test_customer, twilio_configured):
    client.post("/api/v1/messaging/sms/send", headers=_auth(test_token), json=_sms_payload(test_customer.id, "First"))
    client.post("/api/v1/messaging/sms/send", headers=_auth(test_token), json=_sms_payload(test_customer.id, "Second"))

    response = client.get(f"/api/v1/messaging/history/{test_customer.id}", headers=_auth(test_token))

    assert response.status_code == 200
    bodies = {m["body"] for m in response.json()}
    assert bodies == {"First", "Second"}
