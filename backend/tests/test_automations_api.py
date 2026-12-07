"""Workflow automation API: rules, the run log, retries, notifications, roles, the feature gate and isolation."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.config import settings
from app.models.models import Automation, AutomationRun, Call, Tenant, User, UserNotification
from app.services.automations.catalog import CALL_MISSED
from app.services.automations.engine import call_snapshot, emit_event
from app.services.clock import utc_now
from tests.support import Seed, rows, run_db, update_row, utc_now_naive

ROUTES = (
    "/api/v1/automations",
    "/api/v1/automations/catalog",
    "/api/v1/automations/runs",
    "/api/v1/automations/notifications",
)


def _body(**overrides) -> dict:
    body = {
        "name": "Call back missed callers",
        "trigger": "call.missed",
        "actions": [{"type": "create_task", "title": "Call {{contact.first_name}} back", "due_in_hours": 2}],
    }
    body.update(overrides)
    return body


def _create(client: TestClient, headers: dict, **overrides) -> dict:
    response = client.post("/api/v1/automations", json=_body(**overrides), headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _emit_missed_call(seed: Seed, owner: dict) -> list[str]:
    """Record a missed call and fire the workspace's call.missed rules. Returns the ids of the runs created."""
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound")

    async def work(db):
        call = await db.get(Call, call_id)
        runs = await emit_event(
            db,
            tenant_id=owner["tenant_id"],
            trigger=CALL_MISSED,
            subject_id=call.id,
            snapshot={"call": call_snapshot(call)},
            contact_id=None,
            moment=utc_now(),
        )
        await db.commit()
        return [str(run.id) for run in runs]

    return run_db(work)


def test_the_routes_answer_404_while_the_automation_module_is_disabled(
    client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch
) -> None:
    owner = seed.owner("auto-gate")
    monkeypatch.setattr(settings, "AUTOMATIONS_MODULE_ENABLED", False)
    headers = Seed.headers(owner["access_token"])
    for path in ROUTES:
        assert client.get(path, headers=headers).status_code == 404, path
    assert client.post("/api/v1/automations", json=_body(), headers=headers).status_code == 404
    assert client.get(f"/api/v1/automations/{uuid4()}", headers=headers).status_code == 404


def test_the_catalog_lists_triggers_fields_actions_and_the_update_choices(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-catalog")
    response = client.get("/api/v1/automations/catalog", headers=Seed.headers(owner["access_token"]))
    assert response.status_code == 200, response.text
    catalog = response.json()
    triggers = {trigger["key"]: trigger for trigger in catalog["triggers"]}
    assert set(triggers) == {"lead.created", "call.missed", "call.completed", "deal.stage_changed", "schedule.recurring"}
    assert triggers["schedule.recurring"]["schedule"] is True
    assert triggers["lead.created"]["has_owner"] is True
    stage = next(field for field in triggers["deal.stage_changed"]["condition_fields"] if field["field"] == "deal.stage_key")
    assert stage["kind"] == "text" and "eq" in stage["operators"]
    assert "contact.first_name" in triggers["call.missed"]["merge_fields"]
    assert {action["key"] for action in catalog["actions"]} == {"send_sms", "send_email", "create_task", "update_field", "notify_user"}
    assert catalog["update_fields"]["contact"]["priority"] == ["high", "medium", "low"]
    assert "converted" not in catalog["lead_statuses"]
    assert catalog["valueless_operators"] == ["is_set", "is_not_set"]


def test_a_rule_is_created_read_listed_filtered_and_renamed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-crud")
    headers = Seed.headers(owner["access_token"])
    rule = _create(
        client,
        headers,
        conditions=[{"field": "call.direction", "operator": "eq", "value": "inbound"}],
    )
    assert rule["trigger"] == "call.missed"
    assert rule["is_active"] is True
    assert rule["next_run_at"] is None
    assert rule["conditions"] == [{"field": "call.direction", "operator": "eq", "value": "inbound"}]
    assert rule["actions"] == [
        {"type": "create_task", "title": "Call {{contact.first_name}} back", "due_in_hours": 2, "assign_to_owner": False}
    ]
    assert rule["created_by"] == str(owner["user_id"])

    fetched = client.get(f"/api/v1/automations/{rule['id']}", headers=headers)
    assert fetched.status_code == 200 and fetched.json()["name"] == "Call back missed callers"

    _create(client, headers, name="Paused", is_active=False, trigger="call.completed")
    listed = client.get("/api/v1/automations", headers=headers).json()
    assert listed["total"] == 2 and len(listed["items"]) == 2
    active = client.get("/api/v1/automations", params={"is_active": True}, headers=headers).json()
    assert [item["name"] for item in active["items"]] == ["Call back missed callers"]
    by_trigger = client.get("/api/v1/automations", params={"trigger": "call.completed"}, headers=headers).json()
    assert by_trigger["total"] == 1

    renamed = client.patch(f"/api/v1/automations/{rule['id']}", json={"name": "Ring back"}, headers=headers)
    assert renamed.status_code == 200 and renamed.json()["name"] == "Ring back"
    assert renamed.json()["conditions"] == rule["conditions"]


def test_an_invalid_rule_is_refused_with_every_problem_listed(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-invalid")
    response = client.post(
        "/api/v1/automations",
        json=_body(
            trigger="call.missed",
            conditions=[{"field": "lead.status", "operator": "eq", "value": "new"}],
            actions=[{"type": "create_task", "title": "Hi {{contact.nickname}}"}],
        ),
        headers=Seed.headers(owner["access_token"]),
    )
    assert response.status_code == 422
    detail = response.json()["detail"]
    assert isinstance(detail, list) and len(detail) == 2
    assert any("is not a field of this trigger" in line for line in detail)
    assert any("Unknown merge field" in line for line in detail)


def test_a_malformed_rule_body_is_refused_by_its_shape(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-shape")
    headers = Seed.headers(owner["access_token"])
    assert client.post("/api/v1/automations", json=_body(actions=[]), headers=headers).status_code == 422
    assert client.post("/api/v1/automations", json=_body(name="   "), headers=headers).status_code == 422
    assert client.post("/api/v1/automations", json=_body(extra="x"), headers=headers).status_code == 422
    unknown_operator = _body(conditions=[{"field": "call.status", "operator": "between", "value": "x"}])
    assert client.post("/api/v1/automations", json=unknown_operator, headers=headers).status_code == 422


def test_a_patch_cannot_blank_a_required_field_and_re_validates_the_whole_rule(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-patch")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers)
    url = f"/api/v1/automations/{rule['id']}"
    assert client.patch(url, json={"name": None}, headers=headers).status_code == 422
    assert client.patch(url, json={"actions": None}, headers=headers).status_code == 422
    assert client.patch(url, json={"is_active": None}, headers=headers).status_code == 422
    # Changing the trigger to a schedule without its settings fails, even though only the trigger was sent.
    refused = client.patch(url, json={"trigger": "schedule.recurring"}, headers=headers)
    assert refused.status_code == 422
    assert any(line.startswith("Schedule:") for line in refused.json()["detail"])
    # A patch that only changes the actions is checked against the rule's existing trigger.
    bad = client.patch(
        url,
        json={"actions": [{"type": "send_email", "subject": "Hi", "body": "Hello {{deal.title}}"}]},
        headers=headers,
    )
    assert bad.status_code == 422
    assert any("Unknown merge field" in line for line in bad.json()["detail"])
    assert client.get(url, headers=headers).json()["trigger"] == "call.missed"


def test_a_scheduled_rule_gets_its_first_slot_and_loses_it_when_disabled(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-slot")
    headers = Seed.headers(owner["access_token"])
    schedule = {"frequency": "hourly", "segment": {"tag": "vip"}}
    rule = _create(client, headers, trigger="schedule.recurring", trigger_config=schedule)
    assert rule["next_run_at"] is not None
    url = f"/api/v1/automations/{rule['id']}"
    disabled = client.patch(url, json={"is_active": False}, headers=headers).json()
    assert disabled["next_run_at"] is None
    reenabled = client.patch(url, json={"is_active": True}, headers=headers).json()
    assert reenabled["next_run_at"] is not None
    paused = _create(client, headers, name="Later", trigger="schedule.recurring", trigger_config=schedule, is_active=False)
    assert paused["next_run_at"] is None


def test_a_daily_schedule_patch_moves_its_slot_to_the_new_time(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-daily")
    update_row(Tenant, owner["tenant_id"], timezone="UTC")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers, trigger="schedule.recurring", trigger_config={"frequency": "daily", "time": "09:00"})
    assert rule["next_run_at"][11:16] == "09:00"
    moved = client.patch(
        f"/api/v1/automations/{rule['id']}",
        json={"trigger_config": {"frequency": "daily", "time": "17:45"}},
        headers=headers,
    ).json()
    assert moved["next_run_at"][11:16] == "17:45"


def test_only_owners_and_managers_change_rules_and_every_member_reads_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-roles")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers)
    tenant = owner["tenant_id"]
    receptionist = Seed.headers(seed.login(seed.member(tenant, "receptionist", "auto-roles")))
    viewer = Seed.headers(seed.login(seed.member(tenant, "viewer", "auto-roles")))
    manager = Seed.headers(seed.login(seed.member(tenant, "manager", "auto-roles")))

    assert client.post("/api/v1/automations", json=_body(), headers=receptionist).status_code == 403
    assert client.patch(f"/api/v1/automations/{rule['id']}", json={"name": "x"}, headers=viewer).status_code == 403
    assert client.delete(f"/api/v1/automations/{rule['id']}", headers=receptionist).status_code == 403
    assert client.post(f"/api/v1/automations/runs/{uuid4()}/retry", headers=receptionist).status_code == 403

    assert client.get("/api/v1/automations", headers=viewer).status_code == 200
    assert client.get(f"/api/v1/automations/{rule['id']}", headers=receptionist).status_code == 200
    assert client.post("/api/v1/automations", json=_body(name="By manager"), headers=manager).status_code == 201


def test_a_notification_cannot_name_someone_outside_the_workspace_or_an_inactive_member(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-refs")
    tenant = owner["tenant_id"]
    headers = Seed.headers(owner["access_token"])
    other = seed.owner("auto-refs-other")
    outsider = _body(actions=[{"type": "notify_user", "user_id": str(other["user_id"]), "title": "Hi", "body": "There"}])
    refused = client.post("/api/v1/automations", json=outsider, headers=headers)
    assert refused.status_code == 422
    assert any("is not an active member of this workspace" in line for line in refused.json()["detail"])

    member_email = seed.member(tenant, "receptionist", "auto-refs")
    member_id = rows(User, User.email == member_email)[0].id
    colleague = _body(actions=[{"type": "notify_user", "user_id": str(member_id), "title": "Hi", "body": "There"}])
    assert client.post("/api/v1/automations", json=colleague, headers=headers).status_code == 201
    seed.set_user_active_by_email(member_email, False)
    assert client.post("/api/v1/automations", json=colleague, headers=headers).status_code == 422


def test_another_workspace_cannot_read_change_or_delete_a_rule(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-iso-a")
    rule = _create(client, Seed.headers(owner["access_token"]))
    other = Seed.headers(seed.owner("auto-iso-b")["access_token"])
    url = f"/api/v1/automations/{rule['id']}"
    assert client.get(url, headers=other).status_code == 404
    assert client.patch(url, json={"name": "Stolen"}, headers=other).status_code == 404
    assert client.delete(url, headers=other).status_code == 404
    assert client.get("/api/v1/automations", headers=other).json()["total"] == 0


def test_deleting_a_rule_removes_it_and_keeps_its_runs_under_the_old_name(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-delete")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers, name="Temporary")
    run_id = _emit_missed_call(seed, owner)[0]
    deleted = client.delete(f"/api/v1/automations/{rule['id']}", headers=headers)
    assert deleted.status_code == 200 and deleted.json() == {"status": "deleted"}
    assert client.get(f"/api/v1/automations/{rule['id']}", headers=headers).status_code == 404
    run = client.get(f"/api/v1/automations/runs/{run_id}", headers=headers).json()
    assert run["automation_id"] is None and run["automation_name"] == "Temporary"


def test_the_run_log_filters_by_rule_and_status_and_rejects_unknown_statuses(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-log")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers)
    _create(client, headers, name="Second")
    # One call fires both rules, so the log holds one run per rule.
    _emit_missed_call(seed, owner)

    everything = client.get("/api/v1/automations/runs", headers=headers).json()
    assert everything["total"] == 2
    only_first = client.get("/api/v1/automations/runs", params={"automation_id": rule["id"]}, headers=headers).json()
    assert only_first["total"] == 1 and only_first["items"][0]["automation_name"] == "Call back missed callers"
    queued = client.get("/api/v1/automations/runs", params={"status": "queued"}, headers=headers).json()
    assert queued["total"] == 2
    paged = client.get("/api/v1/automations/runs", params={"page": 2, "page_size": 1}, headers=headers).json()
    assert paged["total"] == 2 and len(paged["items"]) == 1
    assert client.get("/api/v1/automations/runs", params={"status": "exploded"}, headers=headers).status_code == 422


def test_a_run_shows_its_steps_and_is_hidden_from_other_workspaces(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-run-detail")
    headers = Seed.headers(owner["access_token"])
    _create(client, headers)
    run_id = _emit_missed_call(seed, owner)[0]
    detail = client.get(f"/api/v1/automations/runs/{run_id}", headers=headers).json()
    assert detail["status"] == "queued"
    assert [step["status"] for step in detail["steps"]] == ["pending"]
    assert detail["steps"][0]["action"] == "create_task"
    other = Seed.headers(seed.owner("auto-run-other")["access_token"])
    assert client.get(f"/api/v1/automations/runs/{run_id}", headers=other).status_code == 404
    assert client.get(f"/api/v1/automations/runs/{uuid4()}", headers=headers).status_code == 404


def test_only_a_failed_run_of_an_active_rule_can_be_retried(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-retry-api")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers)
    run_id = _emit_missed_call(seed, owner)[0]
    queued = client.post(f"/api/v1/automations/runs/{run_id}/retry", headers=headers)
    assert queued.status_code == 409 and queued.json()["detail"] == "Only a failed run can be retried"

    update_row(AutomationRun, UUID(run_id), status="failed", last_error="The provider was down")
    update_row(Automation, UUID(rule["id"]), is_active=False)
    disabled = client.post(f"/api/v1/automations/runs/{run_id}/retry", headers=headers)
    assert disabled.status_code == 409 and "Enable the rule" in disabled.json()["detail"]

    update_row(Automation, UUID(rule["id"]), is_active=True)
    retried = client.post(f"/api/v1/automations/runs/{run_id}/retry", headers=headers)
    assert retried.status_code == 200, retried.text
    assert retried.json()["status"] == "queued" and retried.json()["manual_retries"] == 1

    update_row(AutomationRun, UUID(run_id), status="failed")
    client.delete(f"/api/v1/automations/{rule['id']}", headers=headers)
    gone = client.post(f"/api/v1/automations/runs/{run_id}/retry", headers=headers)
    assert gone.status_code == 409 and "deleted" in gone.json()["detail"]


def test_notifications_are_listed_unread_first_and_only_their_owner_can_mark_them_read(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-notes")
    headers = Seed.headers(owner["access_token"])
    other = seed.owner("auto-notes-other")
    now = utc_now_naive()

    async def work(db):
        db.add(UserNotification(
            tenant_id=owner["tenant_id"], user_id=owner["user_id"], title="Older", body="One",
            created_at=now - timedelta(minutes=5),
        ))
        db.add(UserNotification(
            tenant_id=owner["tenant_id"], user_id=owner["user_id"], title="Newer", body="Two", created_at=now,
        ))
        db.add(UserNotification(
            tenant_id=other["tenant_id"], user_id=other["user_id"], title="Theirs", body="Three", created_at=now,
        ))
        await db.commit()

    run_db(work)
    listed = client.get("/api/v1/automations/notifications", headers=headers).json()
    assert listed["unread"] == 2
    assert [item["title"] for item in listed["items"]] == ["Newer", "Older"]

    target = listed["items"][0]["id"]
    other_headers = Seed.headers(other["access_token"])
    assert client.post(f"/api/v1/automations/notifications/{target}/read", headers=other_headers).status_code == 404
    read = client.post(f"/api/v1/automations/notifications/{target}/read", headers=headers)
    assert read.status_code == 200 and read.json()["read_at"] is not None
    again = client.post(f"/api/v1/automations/notifications/{target}/read", headers=headers)
    assert again.status_code == 200 and again.json()["read_at"] == read.json()["read_at"]
    after = client.get("/api/v1/automations/notifications", params={"limit": 1}, headers=headers).json()
    assert after["unread"] == 1 and len(after["items"]) == 1
    assert client.post(f"/api/v1/automations/notifications/{uuid4()}/read", headers=headers).status_code == 404


def test_a_missing_rule_is_not_found_for_read_update_and_delete(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-missing")
    headers = Seed.headers(owner["access_token"])
    missing = f"/api/v1/automations/{uuid4()}"
    assert client.get(missing, headers=headers).status_code == 404
    assert client.patch(missing, json={"name": "x"}, headers=headers).status_code == 404
    assert client.delete(missing, headers=headers).status_code == 404


def test_a_new_daily_slot_follows_the_tenant_timezone(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-tz")
    update_row(Tenant, owner["tenant_id"], timezone="Asia/Tokyo")
    rule = _create(
        client,
        Seed.headers(owner["access_token"]),
        trigger="schedule.recurring",
        trigger_config={"frequency": "daily", "time": "09:00"},
    )
    slot = rows(Automation, Automation.id == UUID(rule["id"]))[0].next_run_at
    # 09:00 in Tokyo is 00:00 UTC, so the stored slot is at midnight UTC.
    assert (slot.hour, slot.minute) == (0, 0)


def test_a_patch_can_set_and_clear_the_description_and_cannot_blank_the_trigger(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("auto-patch")
    headers = Seed.headers(owner["access_token"])
    rule = _create(client, headers)
    url = f"/api/v1/automations/{rule['id']}"

    described = client.patch(url, json={"description": "Only for missed calls"}, headers=headers)
    assert described.status_code == 200
    assert described.json()["description"] == "Only for missed calls"

    cleared = client.patch(url, json={"description": None}, headers=headers)
    assert cleared.status_code == 200
    assert cleared.json()["description"] is None

    blank_trigger = client.patch(url, json={"trigger": None}, headers=headers)
    assert blank_trigger.status_code == 422
    assert blank_trigger.json()["detail"] == "trigger cannot be empty"
