"""The inbox: replies pass the send policy, notes are never sent, and conversations are tenant-scoped."""

from uuid import UUID


from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Message, User
from app.services import messaging
from app.services.channels import ChannelError
from app.services.clock import utc_now
from tests.messaging_fakes import RecordingChannel
from tests.support import Seed, rows, run_db


def _h(token: str) -> dict:
    return Seed.headers(token)


def _grant(client: TestClient, headers: dict, contact_id: str, channel: str = "sms") -> None:
    response = client.post(
        f"/api/v1/contacts/{contact_id}/consent",
        json={"channel": channel, "status": "granted", "source": "web form", "evidence": "Ticked the box"},
        headers=headers,
    )
    assert response.status_code == 201, response.text


def _contact(client: TestClient, headers: dict, **values) -> str:
    body = {"first_name": "Ada", "phone": "+15550123"}
    body.update(values)
    response = client.post("/api/v1/contacts", json=body, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _inbound(seed: Seed, tenant_id: UUID, raw_from: str, body: str, sid: str) -> None:
    """Store an inbound message directly, to set up a conversation the webhook would have created."""

    async def work(db):
        await messaging.record_inbound_sms(
            db, tenant_id=tenant_id, raw_from=raw_from, body=body, provider_message_id=sid, moment=utc_now()
        )
        await db.commit()

    run_db(work)


def test_the_inbox_is_closed_when_the_messaging_module_is_disabled(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-gate-inbox")
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)

    assert client.get("/api/v1/conversations", headers=_h(owner["access_token"])).status_code == 404
    assert client.get("/api/v1/campaigns", headers=_h(owner["access_token"])).status_code == 404


def test_a_reply_to_a_consenting_contact_is_sent_and_stored(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-reply-ok")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    _inbound(seed, owner["tenant_id"], "+15550123", "Can I book?", "SMin1")

    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]
    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"body": "Yes, Tuesday at 10?"},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["status"] == "sent"
    assert response.json()["direction"] == "outbound"
    assert channel.sent == [("+15550123", "Yes, Tuesday at 10?", None)]


def test_a_reply_without_recorded_consent_is_refused_and_nothing_is_stored(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("acme-reply-noconsent")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMin2")
    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Hi"}, headers=headers
    )

    assert response.status_code == 409
    assert "No consent is recorded" in response.json()["detail"]
    assert channel.sent == []
    assert rows(Message, Message.body == "Hi") == []
    assert contact_id


def test_a_contact_who_opted_out_cannot_be_replied_to(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-reply-optout")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    client.post(
        f"/api/v1/contacts/{contact_id}/consent",
        json={"channel": "sms", "status": "revoked", "source": "phone call"},
        headers=headers,
    )
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMin3")
    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Hi"}, headers=headers
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "The contact has opted out of sms"
    assert channel.sent == []


def test_a_provider_refusal_is_stored_as_a_failed_message_with_its_reason(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("acme-reply-fail")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMin4")
    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]
    failing = RecordingChannel(error=ChannelError("Twilio did not accept the message: RuntimeError"))

    async def build(db, tenant_id, channel_name):
        return failing

    monkeypatch.setattr(messaging, "build_channel", build)

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Hi"}, headers=headers
    )

    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert "Twilio did not accept" in response.json()["error"]


def test_the_daily_frequency_cap_blocks_further_messages(
    client: TestClient, seed: Seed, channel, monkeypatch
) -> None:
    monkeypatch.setattr(settings, "MESSAGE_FREQUENCY_CAP_PER_DAY", 1)
    owner = seed.owner("acme-cap")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMin5")
    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]
    url = f"/api/v1/conversations/{conversation['id']}/messages"

    assert client.post(url, json={"body": "First"}, headers=headers).status_code == 201
    second = client.post(url, json={"body": "Second"}, headers=headers)

    assert second.status_code == 409
    assert second.json()["detail"] == "The daily message limit for this contact has been reached"
    assert [body for _, body, _ in channel.sent] == ["First"]


def test_a_note_is_stored_in_the_thread_and_never_sent(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-note")
    headers = _h(owner["access_token"])
    _contact(client, headers)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMin6")
    conversation = client.get("/api/v1/conversations", headers=headers).json()["items"][0]

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/notes", json={"body": "Call back after lunch"}, headers=headers
    )
    detail = client.get(f"/api/v1/conversations/{conversation['id']}", headers=headers).json()

    assert response.status_code == 201
    assert response.json()["direction"] == "note"
    assert channel.sent == []
    assert [m["direction"] for m in detail["messages"]] == ["inbound", "note"]


def test_inbound_messages_raise_the_unread_count_until_read(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-unread")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "One", "SMu1")
    _inbound(seed, owner["tenant_id"], "+15550123", "Two", "SMu2")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    assert client.get("/api/v1/conversations", headers=headers).json()["items"][0]["unread_count"] == 2
    cleared = client.post(f"/api/v1/conversations/{conversation_id}/read", headers=headers)

    assert cleared.json()["unread_count"] == 0


def test_the_inbox_lists_unread_first_and_filters(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-filters")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "Ada here", "SMf1")
    _inbound(seed, owner["tenant_id"], "+15550999", "Grace here", "SMf2")
    grace = client.get("/api/v1/conversations?unread_only=true", headers=headers).json()
    client.post(f"/api/v1/conversations/{grace['items'][0]['id']}/read", headers=headers)

    unread = client.get("/api/v1/conversations?unread_only=true", headers=headers).json()
    everything = client.get("/api/v1/conversations", headers=headers).json()
    closed = client.get("/api/v1/conversations?status=closed", headers=headers).json()

    assert unread["total"] == 1
    assert everything["total"] == 2
    assert closed["total"] == 0
    assert everything["items"][0]["unread_count"] >= everything["items"][1]["unread_count"]


def test_an_unknown_conversation_status_filter_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-status-filter")

    response = client.get("/api/v1/conversations?status=bogus", headers=_h(owner["access_token"]))

    assert response.status_code == 422


def test_a_conversation_can_be_assigned_closed_and_prioritised(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-assign")
    headers = _h(owner["access_token"])
    member_email = seed.member(owner["tenant_id"], "receptionist", "acme-assign")
    member_id = rows(User, User.email == member_email)[0].id
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMa1")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    response = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"assignee_id": str(member_id), "priority": "high", "status": "closed"},
        headers=headers,
    )
    unassigned = client.patch(
        f"/api/v1/conversations/{conversation_id}", json={"assignee_id": None}, headers=headers
    )

    assert response.status_code == 200
    assert response.json()["assignee_id"] == str(member_id)
    assert response.json()["priority"] == "high"
    assert response.json()["status"] == "closed"
    assert unassigned.json()["assignee_id"] is None


def test_an_assignee_from_another_workspace_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-assign-foreign")
    other = seed.owner("globex-assign-foreign")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMa2")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    response = client.patch(
        f"/api/v1/conversations/{conversation_id}",
        json={"assignee_id": str(other["user_id"])},
        headers=headers,
    )

    assert response.status_code == 422


def test_an_unknown_priority_or_field_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-bad-patch")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMa3")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    priority = client.patch(f"/api/v1/conversations/{conversation_id}", json={"priority": "urgent"}, headers=headers)
    extra = client.patch(f"/api/v1/conversations/{conversation_id}", json={"contact_id": "x"}, headers=headers)

    assert priority.status_code == 422
    assert extra.status_code == 422


def test_another_workspace_cannot_see_or_reply_to_a_conversation(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-isolated")
    other = seed.owner("globex-isolated")
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMi1")
    conversation_id = client.get("/api/v1/conversations", headers=_h(owner["access_token"])).json()["items"][0]["id"]
    headers = _h(other["access_token"])

    assert client.get(f"/api/v1/conversations/{conversation_id}", headers=headers).status_code == 404
    assert client.post(
        f"/api/v1/conversations/{conversation_id}/messages", json={"body": "Hi"}, headers=headers
    ).status_code == 404
    assert channel.sent == []


def test_a_blank_reply_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-blank-reply")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMb1")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    response = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"body": "   "}, headers=headers)

    assert response.status_code == 422


def test_a_closed_conversation_must_be_reopened_before_replying(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-closed")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMc1")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]
    client.patch(f"/api/v1/conversations/{conversation_id}", json={"status": "closed"}, headers=headers)

    response = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"body": "Hi"}, headers=headers)

    assert response.status_code == 409
    assert channel.sent == []


def test_an_unknown_conversation_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-missing-conv")
    from uuid import uuid4

    response = client.get(f"/api/v1/conversations/{uuid4()}", headers=_h(owner["access_token"]))

    assert response.status_code == 404


def test_twilio_is_needed_for_a_text_reply_but_not_for_reading_the_inbox(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-no-twilio")
    headers = _h(owner["access_token"])
    contact_id = _contact(client, headers)
    _grant(client, headers, contact_id)
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMt1")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]

    response = client.post(f"/api/v1/conversations/{conversation_id}/messages", json={"body": "Hi"}, headers=headers)

    assert response.status_code == 201
    assert response.json()["status"] == "failed"
    assert response.json()["error"]


def test_a_viewer_cannot_send_replies_or_change_assignments(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("acme-viewer")
    headers = _h(owner["access_token"])
    _inbound(seed, owner["tenant_id"], "+15550123", "Hello", "SMv1")
    conversation_id = client.get("/api/v1/conversations", headers=headers).json()["items"][0]["id"]
    viewer = _h(seed.login(seed.member(owner["tenant_id"], "viewer", "acme-viewer")))

    assert client.get("/api/v1/conversations", headers=viewer).status_code == 200
    assert client.post(
        f"/api/v1/conversations/{conversation_id}/messages", json={"body": "Hi"}, headers=viewer
    ).status_code == 403
    assert client.patch(
        f"/api/v1/conversations/{conversation_id}", json={"priority": "high"}, headers=viewer
    ).status_code == 403
    assert channel.sent == []
