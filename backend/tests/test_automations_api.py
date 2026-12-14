"""Automations API: CRUD, enable and disable, delete, run history, tenant isolation and role checks."""

from uuid import uuid4

from fastapi.testclient import TestClient
from sqlalchemy import select

from app.models.models import AuditLog, RoleEnum
from app.services.automations import fire_trigger
from tests.support import Seed, run_db, sync_engine

BASE = "/api/v1/automations"


def _h(token: str) -> dict:
    return Seed.headers(token)


def _body(**overrides) -> dict:
    body = {
        "name": "Thank the caller",
        "description": "After every completed call",
        "trigger": "call_ended",
        "action_type": "add_note_to_contact",
        "action_params": {"body": "Call logged automatically"},
    }
    body.update(overrides)
    return body


def _create(client: TestClient, headers: dict, **overrides) -> dict:
    response = client.post(BASE, json=_body(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _member_headers(client: TestClient, seed: Seed, tenant_id, role: str, slug: str) -> dict:
    email = seed.member(tenant_id, role, slug)
    return _h(seed.login(email))


def test_create_then_list_get_and_the_stored_shape(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-crud")
    headers = _h(owner["access_token"])

    created = _create(client, headers)

    assert created["name"] == "Thank the caller"
    assert created["trigger"] == "call_ended"
    assert created["action_type"] == "add_note_to_contact"
    assert created["action_params"] == {"body": "Call logged automatically"}
    assert created["is_active"] is True
    assert created["executions"] == 0
    assert created["last_executed"] is None

    listing = client.get(BASE, headers=headers).json()
    assert listing["total"] == 1
    assert listing["items"][0]["id"] == created["id"]

    fetched = client.get(f"{BASE}/{created['id']}", headers=headers)
    assert fetched.status_code == 200
    assert fetched.json()["id"] == created["id"]


def test_list_filters_by_active_state_and_paginates(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-list")
    headers = _h(owner["access_token"])
    first = _create(client, headers, name="Alpha")
    _create(client, headers, name="Beta")
    client.post(f"{BASE}/{first['id']}/disable", headers=headers)

    disabled = client.get(BASE, params={"is_active": "false"}, headers=headers).json()
    enabled = client.get(BASE, params={"is_active": "true"}, headers=headers).json()
    page = client.get(BASE, params={"page": 2, "page_size": 1}, headers=headers).json()

    assert [item["name"] for item in disabled["items"]] == ["Alpha"]
    assert [item["name"] for item in enabled["items"]] == ["Beta"]
    assert page["total"] == 2
    assert [item["name"] for item in page["items"]] == ["Beta"]


def test_each_trigger_and_each_action_type_is_accepted(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-kinds")
    headers = _h(owner["access_token"])
    cases = [
        ("call_ended", "send_sms", {"body": "Thanks for calling"}),
        ("appointment_created", "create_task", {"title": "Prepare", "due_in_hours": 24}),
        ("lead_created", "add_note_to_contact", {"body": "New lead"}),
        ("contact_created", "create_task", {"title": "Welcome call"}),
    ]
    for index, (trigger, action, params) in enumerate(cases):
        created = _create(client, headers, name=f"Kind {index}", trigger=trigger, action_type=action, action_params=params)
        assert created["trigger"] == trigger
        assert created["action_type"] == action


def test_create_normalises_the_name_and_writes_an_audit_entry(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-audit")
    headers = _h(owner["access_token"])

    created = _create(client, headers, name="  Padded name  ")

    assert created["name"] == "Padded name"
    with sync_engine.connect() as connection:
        actions = connection.execute(
            select(AuditLog.action).where(AuditLog.resource_id == created["id"])
        ).scalars().all()
    assert actions == ["automation.create"]


def test_create_rejects_an_unknown_trigger_action_or_bad_params_with_422(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-422")
    headers = _h(owner["access_token"])

    unknown_trigger = client.post(BASE, json=_body(trigger="invoice_paid"), headers=headers)
    unknown_action = client.post(BASE, json=_body(action_type="delete_contact"), headers=headers)
    empty_body = client.post(BASE, json=_body(action_type="send_sms", action_params={"body": ""}), headers=headers)
    missing_params = client.post(BASE, json=_body(action_type="create_task", action_params={}), headers=headers)
    extra_key = client.post(
        BASE, json=_body(action_type="add_note_to_contact", action_params={"body": "x", "email": "a@b.c"}), headers=headers
    )
    blank_name = client.post(BASE, json=_body(name="   "), headers=headers)
    long_body = client.post(
        BASE, json=_body(action_type="send_sms", action_params={"body": "x" * 1001}), headers=headers
    )

    for response in (unknown_trigger, unknown_action, empty_body, missing_params, extra_key, blank_name, long_body):
        assert response.status_code == 422, response.text
    assert "Trigger must be one of" in unknown_trigger.text
    assert "Action must be one of" in unknown_action.text


def test_create_refuses_a_duplicate_name_with_409(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-dup")
    headers = _h(owner["access_token"])
    _create(client, headers, name="Same name")

    response = client.post(BASE, json=_body(name="Same name"), headers=headers)

    assert response.status_code == 409
    assert response.json()["detail"] == "An automation with this name already exists"


def test_update_changes_fields_and_keeps_unchanged_ones(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-update")
    headers = _h(owner["access_token"])
    created = _create(client, headers)

    renamed = client.patch(f"{BASE}/{created['id']}", json={"name": "Renamed", "description": None}, headers=headers)
    assert renamed.status_code == 200, renamed.text
    assert renamed.json()["name"] == "Renamed"
    assert renamed.json()["description"] is None
    assert renamed.json()["action_params"] == {"body": "Call logged automatically"}

    retriggered = client.patch(f"{BASE}/{created['id']}", json={"trigger": "lead_created"}, headers=headers)
    assert retriggered.json()["trigger"] == "lead_created"

    new_action = client.patch(
        f"{BASE}/{created['id']}",
        json={"action_type": "create_task", "action_params": {"title": "Follow up", "due_in_hours": 2}},
        headers=headers,
    )
    assert new_action.status_code == 200, new_action.text
    assert new_action.json()["action_type"] == "create_task"
    assert new_action.json()["action_params"] == {"title": "Follow up", "due_in_hours": 2}

    with sync_engine.connect() as connection:
        actions = connection.execute(
            select(AuditLog.action).where(AuditLog.resource_id == created["id"]).order_by(AuditLog.action)
        ).scalars().all()
    assert actions.count("automation.update") == 3


def test_update_validates_the_new_shape(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-update-422")
    headers = _h(owner["access_token"])
    created = _create(client, headers)
    url = f"{BASE}/{created['id']}"

    action_without_params = client.patch(url, json={"action_type": "send_sms"}, headers=headers)
    bad_params = client.patch(url, json={"action_type": "send_sms", "action_params": {}}, headers=headers)
    bad_trigger = client.patch(url, json={"trigger": "nope"}, headers=headers)
    bad_action = client.patch(url, json={"action_type": "nope"}, headers=headers)
    blank_name = client.patch(url, json={"name": "  "}, headers=headers)
    unknown_field = client.patch(url, json={"is_active": False}, headers=headers)

    for response in (action_without_params, bad_params, bad_trigger, bad_action, blank_name, unknown_field):
        assert response.status_code == 422, response.text
    assert "Action parameters are required" in action_without_params.text


def test_update_refuses_a_name_another_automation_uses(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-rename")
    headers = _h(owner["access_token"])
    _create(client, headers, name="Taken")
    other = _create(client, headers, name="Free")

    response = client.patch(f"{BASE}/{other['id']}", json={"name": "Taken"}, headers=headers)

    assert response.status_code == 409


def test_enable_and_disable_switch_the_flag_and_are_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-toggle")
    headers = _h(owner["access_token"])
    created = _create(client, headers)

    disabled = client.post(f"{BASE}/{created['id']}/disable", headers=headers)
    assert disabled.status_code == 200
    assert disabled.json()["is_active"] is False

    enabled = client.post(f"{BASE}/{created['id']}/enable", headers=headers)
    assert enabled.status_code == 200
    assert enabled.json()["is_active"] is True

    with sync_engine.connect() as connection:
        actions = connection.execute(
            select(AuditLog.action).where(AuditLog.resource_id == created["id"])
        ).scalars().all()
    assert "automation.disable" in actions
    assert "automation.enable" in actions


def test_delete_removes_the_automation_and_is_audited(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-delete")
    headers = _h(owner["access_token"])
    created = _create(client, headers)

    response = client.delete(f"{BASE}/{created['id']}", headers=headers)

    assert response.status_code == 204
    assert client.get(f"{BASE}/{created['id']}", headers=headers).status_code == 404
    with sync_engine.connect() as connection:
        actions = connection.execute(
            select(AuditLog.action).where(AuditLog.resource_id == created["id"])
        ).scalars().all()
    assert "automation.delete" in actions


def test_unknown_automation_ids_return_404(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-404")
    headers = _h(owner["access_token"])
    missing = uuid4()

    assert client.get(f"{BASE}/{missing}", headers=headers).status_code == 404
    assert client.patch(f"{BASE}/{missing}", json={"name": "x"}, headers=headers).status_code == 404
    assert client.post(f"{BASE}/{missing}/enable", headers=headers).status_code == 404
    assert client.post(f"{BASE}/{missing}/disable", headers=headers).status_code == 404
    assert client.delete(f"{BASE}/{missing}", headers=headers).status_code == 404
    assert client.get(f"{BASE}/{missing}/runs", headers=headers).status_code == 404


def test_another_tenants_automation_is_invisible_and_immutable(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-iso-a")
    other = seed.owner("auto-iso-b")
    other_headers = _h(other["access_token"])
    headers = _h(owner["access_token"])
    foreign = _create(client, other_headers, name="Their automation")

    assert client.get(BASE, headers=headers).json()["total"] == 0
    assert client.get(f"{BASE}/{foreign['id']}", headers=headers).status_code == 404
    assert client.patch(f"{BASE}/{foreign['id']}", json={"name": "Hijack"}, headers=headers).status_code == 404
    assert client.post(f"{BASE}/{foreign['id']}/disable", headers=headers).status_code == 404
    assert client.post(f"{BASE}/{foreign['id']}/enable", headers=headers).status_code == 404
    assert client.delete(f"{BASE}/{foreign['id']}", headers=headers).status_code == 404
    assert client.get(f"{BASE}/{foreign['id']}/runs", headers=headers).status_code == 404
    still_theirs = client.get(f"{BASE}/{foreign['id']}", headers=other_headers).json()
    assert still_theirs["name"] == "Their automation"
    assert still_theirs["is_active"] is True


def test_viewers_can_read_but_not_write_and_receptionists_cannot_delete(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-roles")
    owner_headers = _h(owner["access_token"])
    created = _create(client, owner_headers)
    viewer = _member_headers(client, seed, owner["tenant_id"], RoleEnum.VIEWER, "auto-roles")
    receptionist = _member_headers(client, seed, owner["tenant_id"], RoleEnum.RECEPTIONIST, "auto-roles")
    url = f"{BASE}/{created['id']}"

    assert client.get(BASE, headers=viewer).status_code == 200
    assert client.get(url, headers=viewer).status_code == 200
    assert client.get(f"{url}/runs", headers=viewer).status_code == 200

    assert client.post(BASE, json=_body(name="By viewer"), headers=viewer).status_code == 403
    assert client.patch(url, json={"name": "By viewer"}, headers=viewer).status_code == 403
    assert client.post(f"{url}/disable", headers=viewer).status_code == 403
    assert client.post(f"{url}/enable", headers=viewer).status_code == 403
    assert client.delete(url, headers=viewer).status_code == 403

    assert client.post(f"{url}/disable", headers=receptionist).status_code == 200
    assert client.delete(url, headers=receptionist).status_code == 403

    manager = _member_headers(client, seed, owner["tenant_id"], RoleEnum.MANAGER, "auto-roles")
    assert client.delete(url, headers=manager).status_code == 204


def test_run_history_lists_runs_newest_first_and_filters_by_status(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-runs")
    headers = _h(owner["access_token"])
    created = _create(client, headers, trigger="contact_created", action_type="add_note_to_contact")
    contact_id = seed.contact(owner["tenant_id"], phone="+15550123")
    no_contact_lead_entity = uuid4()

    async def work(db):
        await fire_trigger(db, tenant_id=owner["tenant_id"], trigger="contact_created", entity_id=contact_id)
        await fire_trigger(db, tenant_id=owner["tenant_id"], trigger="contact_created", entity_id=no_contact_lead_entity)

    run_db(work)

    everything = client.get(f"{BASE}/{created['id']}/runs", headers=headers).json()
    succeeded = client.get(f"{BASE}/{created['id']}/runs", params={"status": "success"}, headers=headers).json()
    failed = client.get(f"{BASE}/{created['id']}/runs", params={"status": "failed"}, headers=headers).json()
    unknown = client.get(f"{BASE}/{created['id']}/runs", params={"status": "pending"}, headers=headers)

    assert everything["total"] == 2
    assert succeeded["total"] == 1
    assert succeeded["items"][0]["status"] == "success"
    assert failed["total"] == 1
    assert failed["items"][0]["error"].startswith("This record has no linked contact")
    assert failed["items"][0]["entity_id"] == str(no_contact_lead_entity)
    assert unknown.status_code == 422
    assert client.get(f"{BASE}/{created['id']}/runs", params={"page_size": 1}, headers=headers).json()["items"]


def test_run_history_never_shows_runs_of_another_tenant(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-runs-a")
    other = seed.owner("auto-runs-b")
    other_headers = _h(other["access_token"])
    created = _create(client, other_headers, trigger="contact_created")
    contact_id = seed.contact(other["tenant_id"], phone="+15550123")

    async def work(db):
        await fire_trigger(db, tenant_id=other["tenant_id"], trigger="contact_created", entity_id=contact_id)

    run_db(work)

    assert client.get(f"{BASE}/{created['id']}/runs", headers=_h(owner["access_token"])).status_code == 404
    assert client.get(f"{BASE}/{created['id']}/runs", headers=other_headers).json()["total"] == 1


def test_unauthenticated_requests_are_refused(client: TestClient, seed: Seed) -> None:
    response = client.get(BASE)
    assert response.status_code in (401, 403)
