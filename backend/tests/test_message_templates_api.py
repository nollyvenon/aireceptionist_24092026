"""Message templates: the workspace's reusable text, validated like campaigns and kept inside the tenant."""

from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import AuditLog, MessageTemplate
from tests.support import Seed, rows
from tests.test_messaging_api import _h


def _template(client: TestClient, headers: dict, **overrides) -> dict:
    body = {"name": "Welcome", "channel": "sms", "body": "Thanks for calling. Reply STOP to opt out."}
    body.update(overrides)
    response = client.post("/api/v1/message-templates", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def test_the_template_library_is_closed_when_messaging_is_disabled(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("acme-tpl-gate")
    monkeypatch.setattr(settings, "MESSAGING_MODULE_ENABLED", False)

    response = client.get("/api/v1/message-templates", headers=_h(owner["access_token"]))

    assert response.status_code == 404


def test_a_template_is_created_and_listed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-create")
    headers = _h(owner["access_token"])

    created = _template(client, headers, name="  Welcome  ")
    listed = client.get("/api/v1/message-templates", headers=headers).json()

    assert created["name"] == "Welcome"
    assert listed["total"] == 1
    assert listed["items"][0]["id"] == created["id"]
    assert rows(AuditLog, AuditLog.action == "message_template.create", AuditLog.tenant_id == owner["tenant_id"])


def test_an_email_template_needs_a_subject(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-subject")

    response = client.post(
        "/api/v1/message-templates",
        json={"name": "Newsletter", "channel": "email", "subject": "   ", "body": "Hello"},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_text_template_is_limited_to_one_message(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-long")

    response = client.post(
        "/api/v1/message-templates",
        json={"name": "Long", "channel": "sms", "body": "x" * 1601},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_blank_name_or_body_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-blank")
    headers = _h(owner["access_token"])

    blank_name = client.post(
        "/api/v1/message-templates", json={"name": "   ", "channel": "sms", "body": "Hi"}, headers=headers
    )
    blank_body = client.post(
        "/api/v1/message-templates", json={"name": "Hi", "channel": "sms", "body": "   "}, headers=headers
    )

    assert blank_name.status_code == 422
    assert blank_body.status_code == 422


def test_an_unknown_field_is_refused(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-extra")

    response = client.post(
        "/api/v1/message-templates",
        json={"name": "Hi", "channel": "sms", "body": "Hi", "send_now": True},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 422


def test_a_duplicate_name_is_a_conflict(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-dup")
    headers = _h(owner["access_token"])
    _template(client, headers, name="Welcome")

    response = client.post(
        "/api/v1/message-templates",
        json={"name": "Welcome", "channel": "email", "subject": "Hi", "body": "Hello"},
        headers=headers,
    )

    assert response.status_code == 409


def test_the_list_filters_by_channel_and_rejects_an_unknown_one(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-filter")
    headers = _h(owner["access_token"])
    _template(client, headers, name="Text one")
    client.post(
        "/api/v1/message-templates",
        json={"name": "Mail one", "channel": "email", "subject": "Hi", "body": "Hello"},
        headers=headers,
    )

    texts = client.get("/api/v1/message-templates", params={"channel": "sms"}, headers=headers).json()
    unknown = client.get("/api/v1/message-templates", params={"channel": "pigeon"}, headers=headers)

    assert [item["name"] for item in texts["items"]] == ["Text one"]
    assert unknown.status_code == 422


def test_the_list_is_paged(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-page")
    headers = _h(owner["access_token"])
    for name in ("A", "B", "C"):
        _template(client, headers, name=name)

    page = client.get("/api/v1/message-templates", params={"page": 2, "page_size": 2}, headers=headers).json()

    assert page["total"] == 3
    assert [item["name"] for item in page["items"]] == ["C"]


def test_a_template_can_be_edited_and_renamed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-edit")
    headers = _h(owner["access_token"])
    template = _template(client, headers, name="Welcome")

    edited = client.patch(
        f"/api/v1/message-templates/{template['id']}",
        json={"name": "Hello there", "body": "Hi, thanks for calling."},
        headers=headers,
    )

    assert edited.status_code == 200, edited.text
    assert edited.json()["name"] == "Hello there"
    assert edited.json()["body"] == "Hi, thanks for calling."


def test_renaming_to_the_same_name_is_allowed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-same")
    headers = _h(owner["access_token"])
    template = _template(client, headers, name="Welcome")

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}", json={"name": "Welcome"}, headers=headers
    )

    assert response.status_code == 200


def test_renaming_to_another_templates_name_is_a_conflict(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-rename")
    headers = _h(owner["access_token"])
    _template(client, headers, name="Welcome")
    other = _template(client, headers, name="Follow up")

    response = client.patch(f"/api/v1/message-templates/{other['id']}", json={"name": "Welcome"}, headers=headers)

    assert response.status_code == 409


def test_moving_a_template_to_email_needs_a_subject(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-toemail")
    headers = _h(owner["access_token"])
    template = _template(client, headers)

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}", json={"channel": "email"}, headers=headers
    )

    assert response.status_code == 422


def test_a_template_can_gain_a_subject_when_it_becomes_email(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-subject-add")
    headers = _h(owner["access_token"])
    template = _template(client, headers)

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}",
        json={"channel": "email", "subject": "Thanks"},
        headers=headers,
    )

    assert response.status_code == 200
    assert response.json()["subject"] == "Thanks"


def test_a_blank_subject_cannot_be_saved_on_an_email_template(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-clear-email")
    headers = _h(owner["access_token"])
    template = _template(client, headers, channel="email", subject="Old subject", body="Hi")

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}", json={"subject": "  "}, headers=headers
    )

    assert response.status_code == 422


def test_a_blank_subject_is_cleared_on_a_text_template(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-clear-sms")
    headers = _h(owner["access_token"])
    template = _template(client, headers, subject="Stale subject")

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}", json={"subject": "  "}, headers=headers
    )

    assert response.status_code == 200
    assert response.json()["subject"] is None


def test_a_text_template_cannot_be_made_too_long_by_an_edit(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-editlong")
    headers = _h(owner["access_token"])
    template = _template(client, headers)

    response = client.patch(
        f"/api/v1/message-templates/{template['id']}", json={"body": "x" * 1601}, headers=headers
    )

    assert response.status_code == 422


def test_an_edit_of_an_unknown_template_is_not_found(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-missing")

    response = client.patch(
        "/api/v1/message-templates/00000000-0000-0000-0000-000000000001",
        json={"name": "Nope"},
        headers=_h(owner["access_token"]),
    )

    assert response.status_code == 404


def test_another_workspace_cannot_see_or_edit_a_template(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-iso-a")
    template = _template(client, _h(owner["access_token"]))
    other = seed.owner("acme-tpl-iso-b")
    other_headers = _h(other["access_token"])

    listed = client.get("/api/v1/message-templates", headers=other_headers).json()
    edited = client.patch(f"/api/v1/message-templates/{template['id']}", json={"name": "Stolen"}, headers=other_headers)

    assert listed["total"] == 0
    assert edited.status_code == 404


def test_a_viewer_cannot_create_edit_or_delete_templates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-viewer")
    template = _template(client, _h(owner["access_token"]))
    viewer = _h(seed.login(seed.member(owner["tenant_id"], "viewer", "acme-tpl-viewer")))

    created = client.post(
        "/api/v1/message-templates", json={"name": "Mine", "channel": "sms", "body": "Hi"}, headers=viewer
    )
    edited = client.patch(f"/api/v1/message-templates/{template['id']}", json={"name": "X"}, headers=viewer)
    deleted = client.delete(f"/api/v1/message-templates/{template['id']}", headers=viewer)

    assert created.status_code == 403
    assert edited.status_code == 403
    assert deleted.status_code == 403


def test_a_manager_can_delete_a_template_and_the_deletion_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-delete")
    template = _template(client, _h(owner["access_token"]))
    manager = _h(seed.login(seed.member(owner["tenant_id"], "manager", "acme-tpl-delete")))

    deleted = client.delete(f"/api/v1/message-templates/{template['id']}", headers=manager)
    again = client.delete(f"/api/v1/message-templates/{template['id']}", headers=manager)

    assert deleted.status_code == 204
    assert again.status_code == 404
    assert rows(MessageTemplate, MessageTemplate.tenant_id == owner["tenant_id"]) == []
    assert rows(AuditLog, AuditLog.action == "message_template.delete", AuditLog.tenant_id == owner["tenant_id"])


def test_editing_a_template_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("acme-tpl-audit")
    headers = _h(owner["access_token"])
    template = _template(client, headers)

    client.patch(f"/api/v1/message-templates/{template['id']}", json={"body": "New text"}, headers=headers)

    assert rows(AuditLog, AuditLog.action == "message_template.update", AuditLog.tenant_id == owner["tenant_id"])
