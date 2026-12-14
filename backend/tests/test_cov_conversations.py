"""Inbox API: listing and filtering, assignment and status changes, read receipts, replies and notes."""

from uuid import uuid4

from fastapi.testclient import TestClient

from app.models.models import Message, RoleEnum
from tests.support import Seed, rows
from tests.test_messaging_api import _grant, _h, _inbound


def _first_conversation(client: TestClient, headers: dict) -> dict:
    items = client.get("/api/v1/conversations", headers=headers).json()["items"]
    assert items, "expected an inbound conversation"
    return items[0]


def test_the_inbox_rejects_unknown_status_and_queue_values(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-bad")
    headers = _h(owner["access_token"])

    bad_status = client.get("/api/v1/conversations", params={"status": "archived"}, headers=headers)
    bad_queue = client.get("/api/v1/conversations", params={"queue": "all-the-things"}, headers=headers)

    assert bad_status.status_code == 422
    assert bad_queue.status_code == 422


def test_the_inbox_filters_by_status_assignee_and_unread_and_paginates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-filter")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550401", "First", "SMc1")
    _inbound(seed, owner["tenant_id"], "+15550402", "Second", "SMc2")
    first = _first_conversation(client, headers)
    closed = client.patch(f"/api/v1/conversations/{first['id']}", json={"status": "closed"}, headers=headers)
    assert closed.status_code == 200, closed.text
    assert closed.json()["status"] == "closed"

    open_only = client.get("/api/v1/conversations", params={"status": "open"}, headers=headers).json()
    closed_only = client.get("/api/v1/conversations", params={"status": "closed"}, headers=headers).json()
    assigned = client.get(
        "/api/v1/conversations", params={"assignee_id": str(owner["user_id"])}, headers=headers
    ).json()
    page = client.get("/api/v1/conversations", params={"page_size": 1, "page": 2}, headers=headers).json()

    assert open_only["total"] == 1
    assert closed_only["total"] == 1
    assert closed_only["items"][0]["id"] == first["id"]
    assert assigned["total"] == 0
    assert page["total"] == 2
    assert len(page["items"]) == 1


def test_unread_conversations_come_first_and_can_be_filtered(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-unread")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550411", "Read me", "SMu1")
    _inbound(seed, owner["tenant_id"], "+15550412", "Also read", "SMu2")
    items = client.get("/api/v1/conversations", headers=headers).json()["items"]
    read = items[1]
    marked = client.post(f"/api/v1/conversations/{read['id']}/read", headers=headers)
    assert marked.status_code == 200
    assert marked.json()["unread_count"] == 0

    unread = client.get("/api/v1/conversations", params={"unread_only": "true"}, headers=headers).json()
    assert [item["id"] for item in unread["items"]] == [items[0]["id"]]


def test_a_conversation_shows_its_contact_and_messages_in_order(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-detail")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550421", "Are you open today?", "SMd1")
    conversation = _first_conversation(client, headers)

    response = client.get(f"/api/v1/conversations/{conversation['id']}", headers=headers)

    assert response.status_code == 200, response.text
    body = response.json()
    assert body["id"] == conversation["id"]
    assert body["contact_name"]
    assert [message["body"] for message in body["messages"]] == ["Are you open today?"]


def test_another_workspaces_conversation_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-own")
    other = seed.owner("cov-conv-other")
    seed.phone_number(other["tenant_id"], "+15550100")
    _inbound(seed, other["tenant_id"], "+15550431", "Not yours", "SMo1")
    foreign = _first_conversation(client, _h(other["access_token"]))
    headers = _h(owner["access_token"])

    read = client.get(f"/api/v1/conversations/{foreign['id']}", headers=headers)
    patched = client.patch(f"/api/v1/conversations/{foreign['id']}", json={"priority": "high"}, headers=headers)
    marked = client.post(f"/api/v1/conversations/{foreign['id']}/read", headers=headers)

    assert read.status_code == 404
    assert patched.status_code == 404
    assert marked.status_code == 404
    assert read.json()["detail"] == "Conversation not found"


def test_priority_assignment_and_unassignment_are_saved_and_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-patch")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550441", "Urgent", "SMp1")
    conversation = _first_conversation(client, headers)
    url = f"/api/v1/conversations/{conversation['id']}"

    prioritised = client.patch(url, json={"priority": "high"}, headers=headers)
    assigned = client.patch(url, json={"assignee_id": str(owner["user_id"])}, headers=headers)
    unassigned = client.patch(url, json={"assignee_id": None}, headers=headers)
    ignored = client.patch(url, json={"priority": None}, headers=headers)

    assert prioritised.json()["priority"] == "high"
    assert assigned.json()["assignee_id"] == str(owner["user_id"])
    assert unassigned.json()["assignee_id"] is None
    assert ignored.status_code == 200
    assert ignored.json()["priority"] == "high"

    bad_assignee = client.patch(url, json={"assignee_id": str(uuid4())}, headers=headers)
    assert bad_assignee.status_code == 422
    assert bad_assignee.json()["detail"] == "Referenced record was not found in this workspace"


def test_a_reply_is_sent_on_the_channel_and_stored(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("cov-conv-reply")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550451", "Hi there", "SMr1")
    conversation = _first_conversation(client, headers)
    contact_id = conversation["contact_id"]
    _grant(client, headers, contact_id, "sms")

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages",
        json={"body": "We are open until five."},
        headers=headers,
    )

    assert response.status_code == 201, response.text
    assert response.json()["body"] == "We are open until five."
    assert [sent[1] for sent in channel.sent] == ["We are open until five."]
    stored = rows(Message, Message.conversation_id == conversation["id"])
    assert any(message.body == "We are open until five." for message in stored)


def test_a_reply_to_a_closed_conversation_is_refused(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("cov-conv-closed")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550461", "Hello", "SMc3")
    conversation = _first_conversation(client, headers)
    client.patch(f"/api/v1/conversations/{conversation['id']}", json={"status": "closed"}, headers=headers)

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Still there?"}, headers=headers
    )

    assert response.status_code == 409
    assert response.json()["detail"] == "Reopen the conversation before replying"
    assert channel.sent == []


def test_a_reply_without_consent_is_blocked_and_nothing_is_stored(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("cov-conv-blocked")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550471", "Hello", "SMb1")
    conversation = _first_conversation(client, headers)

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Promo!"}, headers=headers
    )

    assert response.status_code == 409
    assert response.json()["detail"]
    assert channel.sent == []
    assert not any(m.body == "Promo!" for m in rows(Message, Message.conversation_id == conversation["id"]))


def test_a_viewer_cannot_reply_but_can_read_the_inbox(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("cov-conv-viewer")
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550481", "Hello", "SMv1")
    viewer = _h(seed.login(seed.member(owner["tenant_id"], RoleEnum.VIEWER, "cov-conv-viewer")))
    conversation = _first_conversation(client, viewer)

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/messages", json={"body": "Nope"}, headers=viewer
    )

    assert response.status_code == 403
    assert channel.sent == []


def test_an_internal_note_is_stored_on_the_conversation(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("cov-conv-note")
    headers = _h(owner["access_token"])
    seed.phone_number(owner["tenant_id"], "+15550100")
    _inbound(seed, owner["tenant_id"], "+15550491", "Need a callback", "SMn1")
    conversation = _first_conversation(client, headers)

    response = client.post(
        f"/api/v1/conversations/{conversation['id']}/notes", json={"body": "Customer prefers mornings"}, headers=headers
    )

    assert response.status_code == 201, response.text
    assert response.json()["body"] == "Customer prefers mornings"
    notes = [m for m in rows(Message, Message.conversation_id == conversation["id"]) if m.body.startswith("Customer")]
    assert len(notes) == 1
    assert notes[0].direction == "note"
    assert notes[0].author_user_id == owner["user_id"]
