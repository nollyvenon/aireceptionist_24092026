"""Workflow automation engine: events fire rules, steps run in order and commit as they go, failures back off
and then fail, a manual retry repeats only the failed step, and a run never leaves its workspace."""

from datetime import timedelta
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import delete

from app.config import settings
from app.models.models import AutomationRun, BackgroundJob, Call, Contact, Task, User, UserNotification
from app.services.automations.catalog import CALL_COMPLETED, CALL_MISSED, DEAL_STAGE_CHANGED, LEAD_CREATED
from app.services.automations.engine import RUN_JOB_KIND, call_snapshot, emit_event
from app.services.call_lifecycle import apply_provider_status
from app.services.channels import ChannelError
from app.services.clock import utc_now
from app.services.jobs import enqueue_job, run_due_jobs
from tests.support import Seed, rows, run_db
from tests.test_messaging_api import _grant, _h

NO_CONSENT = "No consent is recorded to contact the person by sms"


def _rule(client: TestClient, headers: dict, **overrides) -> dict:
    body = {
        "name": "Rule",
        "trigger": "call.missed",
        "actions": [{"type": "create_task", "title": "Call back"}],
    }
    body.update(overrides)
    response = client.post("/api/v1/automations", json=body, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _contact(client: TestClient, headers: dict, name: str = "Ada", phone: str | None = "+15550101", **extra) -> str:
    body = {"first_name": name, **extra}
    if phone is not None:
        body["phone"] = phone
    response = client.post("/api/v1/contacts", json=body, headers=headers)
    assert response.status_code in (200, 201), response.text
    return response.json()["id"]


def _lead(client: TestClient, headers: dict, **fields) -> dict:
    response = client.post("/api/v1/leads", json={"first_name": "Ada", **fields}, headers=headers)
    assert response.status_code == 201, response.text
    return response.json()


def _run_jobs(hours: int = 1) -> None:
    """Run every due job as the worker would, with the clock moved on so retry backoff has elapsed."""

    async def work(db):
        return await run_due_jobs(db, worker_id="engine-test", limit=100, now=utc_now() + timedelta(hours=hours))

    run_db(work)


def _fire(trigger: str, call_id: UUID, tenant_id: UUID) -> list[str]:
    """Record an event about a call and fire the workspace's rules for it. Returns the ids of the runs created."""

    async def work(db):
        call = await db.get(Call, call_id)
        runs = await emit_event(
            db,
            tenant_id=tenant_id,
            trigger=trigger,
            subject_id=call.id,
            snapshot={"call": call_snapshot(call)},
            contact_id=call.contact_id,
            moment=utc_now(),
        )
        await db.commit()
        return [str(run.id) for run in runs]

    return run_db(work)


def _complete(call_id: UUID) -> bool:
    """Apply a provider's "completed" status to a call, as the status webhook does. Returns True if the call changed."""

    async def work(db):
        call = await db.get(Call, call_id)
        return await apply_provider_status(db, call, "completed", 42, utc_now())

    return run_db(work)


def _runs(tenant_id: UUID, automation_id: str | None = None) -> list[AutomationRun]:
    conditions = [AutomationRun.tenant_id == tenant_id]
    if automation_id is not None:
        conditions.append(AutomationRun.automation_id == UUID(automation_id))
    return rows(AutomationRun, *conditions)


def _tasks(tenant_id: UUID) -> list[Task]:
    return rows(Task, Task.tenant_id == tenant_id)


def test_a_new_lead_creates_a_task_for_its_owner_and_notifies_them(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-lead")
    headers = _h(owner["access_token"])
    rule = _rule(
        client,
        headers,
        name="New lead follow-up",
        trigger=LEAD_CREATED,
        actions=[
            {"type": "create_task", "title": "Follow up {{lead.first_name}}", "due_in_hours": 24, "assign_to_owner": True},
            {"type": "notify_user", "notify_owner": True, "title": "New lead {{lead.first_name}}",
             "body": "{{lead.company_name}} came in from {{lead.source}}"},
        ],
    )
    _lead(client, headers, owner_id=str(owner["user_id"]), company_name="Globex", source="website")
    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "queued"

    _run_jobs()

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "succeeded"
    assert [step["status"] for step in run.steps] == ["succeeded", "succeeded"]
    (task,) = _tasks(owner["tenant_id"])
    assert task.title == "Follow up Ada"
    assert task.assignee_id == owner["user_id"]
    assert task.due_at is not None
    (note,) = rows(UserNotification, UserNotification.tenant_id == owner["tenant_id"])
    assert note.user_id == owner["user_id"]
    assert note.title == "New lead Ada"
    assert note.body == "Globex came in from website"
    assert note.run_id == run.id


def test_a_lead_rule_moves_the_lead_and_skips_steps_that_have_no_target(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-status")
    headers = _h(owner["access_token"])
    _rule(
        client,
        headers,
        trigger=LEAD_CREATED,
        actions=[
            {"type": "update_field", "target": "lead", "field": "status", "value": "contacted"},
            {"type": "notify_user", "notify_owner": True, "title": "Lead", "body": "Please review it"},
        ],
    )
    lead = _lead(client, headers)

    _run_jobs()

    assert client.get(f"/api/v1/leads/{lead['id']}", headers=headers).json()["status"] == "contacted"
    (run,) = _runs(owner["tenant_id"])
    assert run.status == "succeeded"
    assert run.steps[0]["detail"] == "Set lead status to contacted"
    # The lead has no owner, so the notify-owner step has nobody to tell and is skipped, not failed.
    assert run.steps[1]["status"] == "skipped"
    assert run.steps[1]["detail"] == "There is no owner to notify"
    assert rows(UserNotification, UserNotification.tenant_id == owner["tenant_id"]) == []


def test_two_rules_that_set_the_same_status_leave_the_second_one_with_nothing_to_change(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("eng-already")
    headers = _h(owner["access_token"])
    for name in ("First", "Second"):
        _rule(
            client,
            headers,
            name=name,
            trigger=LEAD_CREATED,
            actions=[{"type": "update_field", "target": "lead", "field": "status", "value": "contacted"}],
        )
    _lead(client, headers)

    _run_jobs()

    details = sorted(run.steps[0]["detail"] for run in _runs(owner["tenant_id"]))
    assert details == ["Set lead status to contacted", "status was already contacted"]


def test_a_deal_stage_change_texts_the_contact_only_with_consent_and_always_makes_its_task(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("eng-deal")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", "+15550101")
    rule = _rule(
        client,
        headers,
        name="Stage text",
        trigger=DEAL_STAGE_CHANGED,
        actions=[
            {"type": "send_sms", "body": "Hi {{contact.first_name}}, your {{deal.title}} is now {{deal.stage_key}}"},
            {"type": "create_task", "title": "Check {{deal.title}}"},
        ],
    )
    pipeline = client.post("/api/v1/pipelines", json={"name": "Sales"}, headers=headers).json()
    deal = client.post(
        "/api/v1/deals",
        json={"pipeline_id": pipeline["id"], "title": "Renewal", "contact_id": contact},
        headers=headers,
    ).json()
    moved = client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "qualified"}, headers=headers)
    assert moved.status_code == 200, moved.text

    _run_jobs()

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "succeeded"
    assert [step["status"] for step in run.steps] == ["blocked", "succeeded"]
    assert run.steps[0]["detail"] == NO_CONSENT
    assert channel.sent == []
    (task,) = _tasks(owner["tenant_id"])
    assert task.title == "Check Renewal"
    assert task.deal_id == UUID(deal["id"])
    assert task.contact_id == UUID(contact)

    _grant(client, headers, contact)
    client.post(f"/api/v1/deals/{deal['id']}/stage", json={"stage_key": "proposal"}, headers=headers)

    _run_jobs(hours=2)

    assert channel.sent == [("+15550101", "Hi Ada, your Renewal is now proposal", None)]
    assert len(_tasks(owner["tenant_id"])) == 2


def test_a_condition_that_does_not_hold_logs_a_skipped_run_and_does_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-condition")
    headers = _h(owner["access_token"])
    rule = _rule(
        client,
        headers,
        conditions=[{"field": "call.direction", "operator": "eq", "value": "outbound"}],
    )
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound")

    run_ids = _fire(CALL_MISSED, call_id, owner["tenant_id"])

    assert len(run_ids) == 1
    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "skipped"
    assert run.reason == "The conditions were not met"
    _run_jobs()
    assert _tasks(owner["tenant_id"]) == []


def test_a_missed_call_creates_a_task_linked_to_the_caller_and_sets_their_priority(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-missed")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada")
    _rule(
        client,
        headers,
        trigger=CALL_MISSED,
        actions=[
            {"type": "create_task", "title": "Call {{contact.first_name}} back", "due_in_hours": 2},
            {"type": "update_field", "target": "contact", "field": "priority", "value": "high"},
        ],
    )
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound", contact_id=UUID(contact))
    _fire(CALL_MISSED, call_id, owner["tenant_id"])

    _run_jobs()

    (task,) = _tasks(owner["tenant_id"])
    assert task.title == "Call Ada back"
    assert task.contact_id == UUID(contact)
    assert task.due_at is not None
    assert rows(Contact, Contact.id == UUID(contact))[0].priority == "high"


def test_a_completed_call_texts_its_contact_once_and_a_repeated_webhook_does_not_fire_again(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("eng-completed")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", "+15550101")
    _grant(client, headers, contact)
    _rule(
        client,
        headers,
        name="Thanks",
        trigger=CALL_COMPLETED,
        actions=[{"type": "send_sms", "body": "Thanks for calling, {{contact.first_name}}"}],
    )
    call_id = seed.call(owner["tenant_id"], status="connected", contact_id=UUID(contact))

    assert _complete(call_id) is True
    assert _complete(call_id) is False

    _run_jobs()

    assert channel.sent == [("+15550101", "Thanks for calling, Ada", None)]
    assert len(_runs(owner["tenant_id"])) == 1


def test_an_email_action_writes_to_the_contact_address_with_email_consent(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("eng-email")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada", phone=None, email="ada@example.com")
    _grant(client, headers, contact, channel="email")
    _rule(
        client,
        headers,
        trigger=CALL_COMPLETED,
        actions=[{"type": "send_email", "subject": "Hello {{contact.first_name}}", "body": "Thanks for your call"}],
    )
    call_id = seed.call(owner["tenant_id"], status="connected", contact_id=UUID(contact))
    _complete(call_id)

    _run_jobs()

    assert channel.sent == [("ada@example.com", "Thanks for your call", "Hello Ada")]


def test_a_contact_step_has_nobody_to_act_on_when_the_event_has_no_contact(client: TestClient, seed: Seed, channel) -> None:
    owner = seed.owner("eng-nocontact")
    headers = _h(owner["access_token"])
    rule = _rule(
        client,
        headers,
        trigger=CALL_MISSED,
        actions=[
            {"type": "send_sms", "body": "Sorry we missed you"},
            {"type": "update_field", "target": "contact", "field": "priority", "value": "high"},
        ],
    )
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound")
    _fire(CALL_MISSED, call_id, owner["tenant_id"])

    _run_jobs()

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "succeeded"
    assert [step["detail"] for step in run.steps] == [
        "No contact is linked to this event",
        "No contact is linked to this event",
    ]
    assert channel.sent == []


def test_a_provider_failure_is_retried_with_backoff_then_the_run_is_marked_failed(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("eng-retry")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada")
    _grant(client, headers, contact)
    rule = _rule(
        client,
        headers,
        trigger=CALL_MISSED,
        actions=[
            {"type": "create_task", "title": "Call {{contact.first_name}}"},
            {"type": "send_sms", "body": "Hi {{contact.first_name}}"},
        ],
    )
    channel.error = ChannelError("carrier is down")
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound", contact_id=UUID(contact))
    _fire(CALL_MISSED, call_id, owner["tenant_id"])

    _run_jobs(hours=1)
    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "retrying" and run.attempts == 1
    (job,) = rows(BackgroundJob, BackgroundJob.kind == RUN_JOB_KIND, BackgroundJob.tenant_id == owner["tenant_id"])
    assert job.status == "queued"

    for hours in (2, 3, 4):
        _run_jobs(hours=hours)

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "failed"
    assert run.attempts == 4
    assert run.last_error == "carrier is down"
    assert [step["status"] for step in run.steps] == ["succeeded", "failed"]
    assert run.steps[1]["attempts"] == 4
    assert len(_tasks(owner["tenant_id"])) == 1
    (job,) = rows(BackgroundJob, BackgroundJob.kind == RUN_JOB_KIND, BackgroundJob.tenant_id == owner["tenant_id"])
    assert job.status == "succeeded"


def test_a_manual_retry_sends_the_failed_step_without_repeating_the_steps_that_worked(
    client: TestClient, seed: Seed, channel
) -> None:
    owner = seed.owner("eng-manual")
    headers = _h(owner["access_token"])
    contact = _contact(client, headers, "Ada")
    _grant(client, headers, contact)
    rule = _rule(
        client,
        headers,
        trigger=CALL_MISSED,
        actions=[
            {"type": "create_task", "title": "Call {{contact.first_name}}"},
            {"type": "send_sms", "body": "Hi {{contact.first_name}}"},
        ],
    )
    channel.error = ChannelError("carrier is down")
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound", contact_id=UUID(contact))
    _fire(CALL_MISSED, call_id, owner["tenant_id"])
    for hours in (1, 2, 3, 4):
        _run_jobs(hours=hours)
    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "failed"

    channel.error = None
    retried = client.post(f"/api/v1/automations/runs/{run.id}/retry", headers=headers)
    assert retried.status_code == 200, retried.text

    _run_jobs(hours=10)

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "succeeded"
    assert [step["status"] for step in run.steps] == ["succeeded", "succeeded"]
    assert len(_tasks(owner["tenant_id"])) == 1
    assert channel.sent == [("+15550101", "Hi Ada", None)]


def test_a_rule_disabled_before_its_run_starts_is_skipped_with_the_reason(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-disabled")
    headers = _h(owner["access_token"])
    rule = _rule(client, headers, trigger=LEAD_CREATED, actions=[{"type": "create_task", "title": "Call"}])
    _lead(client, headers)
    assert client.patch(f"/api/v1/automations/{rule['id']}", json={"is_active": False}, headers=headers).status_code == 200

    _run_jobs()

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "skipped"
    assert run.reason == "The rule was disabled before this run started"
    assert _tasks(owner["tenant_id"]) == []


def test_a_rule_deleted_before_its_run_starts_is_skipped_with_the_reason(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-deleted")
    headers = _h(owner["access_token"])
    rule = _rule(client, headers, trigger=LEAD_CREATED, actions=[{"type": "create_task", "title": "Call"}])
    _lead(client, headers)
    assert client.delete(f"/api/v1/automations/{rule['id']}", headers=headers).status_code == 200

    _run_jobs()

    (run,) = _runs(owner["tenant_id"])
    assert run.status == "skipped"
    assert run.reason == "The rule was deleted before this run started"
    assert run.automation_id is None
    assert _tasks(owner["tenant_id"]) == []


def test_a_notification_is_not_sent_to_a_member_who_has_since_left(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-left")
    headers = _h(owner["access_token"])
    member_email = seed.member(owner["tenant_id"], "receptionist", "eng-left")
    member_id = rows(User, User.email == member_email)[0].id
    rule = _rule(
        client,
        headers,
        trigger=LEAD_CREATED,
        actions=[{"type": "notify_user", "user_id": str(member_id), "title": "Lead", "body": "A new lead came in"}],
    )
    seed.set_user_active_by_email(member_email, False)
    _lead(client, headers)

    _run_jobs()

    (run,) = _runs(owner["tenant_id"], rule["id"])
    assert run.status == "succeeded"
    assert run.steps[0]["status"] == "skipped"
    assert run.steps[0]["detail"] == "The recipient is no longer an active staff member"
    assert rows(UserNotification, UserNotification.tenant_id == owner["tenant_id"]) == []


def test_a_run_job_never_executes_a_run_that_belongs_to_another_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-iso-a")
    other = seed.owner("eng-iso-b")
    headers = _h(owner["access_token"])
    _rule(client, headers, trigger=LEAD_CREATED, actions=[{"type": "create_task", "title": "Call"}])
    _lead(client, headers)
    (run,) = _runs(owner["tenant_id"])

    async def work(db):
        # Remove the workspace's own job, so only the foreign one can run.
        await db.execute(delete(BackgroundJob).where(BackgroundJob.tenant_id == owner["tenant_id"]))
        await enqueue_job(
            db,
            tenant_id=other["tenant_id"],
            kind=RUN_JOB_KIND,
            payload={"run_id": str(run.id)},
            idempotency_key=f"foreign-{uuid4()}",
        )
        await db.commit()

    run_db(work)
    _run_jobs()

    assert rows(AutomationRun, AutomationRun.id == run.id)[0].status == "queued"
    assert _tasks(owner["tenant_id"]) == []


def test_a_run_job_for_a_run_that_is_already_finished_or_missing_changes_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("eng-finished")
    headers = _h(owner["access_token"])
    _rule(client, headers, trigger=LEAD_CREATED, actions=[{"type": "create_task", "title": "Call"}])
    _lead(client, headers)
    _run_jobs()
    (run,) = _runs(owner["tenant_id"])
    assert run.status == "succeeded"

    async def work(db):
        await enqueue_job(
            db, tenant_id=owner["tenant_id"], kind=RUN_JOB_KIND,
            payload={"run_id": str(run.id)}, idempotency_key=f"again-{uuid4()}",
        )
        await enqueue_job(
            db, tenant_id=owner["tenant_id"], kind=RUN_JOB_KIND,
            payload={"run_id": str(uuid4())}, idempotency_key=f"missing-{uuid4()}",
        )
        await db.commit()

    run_db(work)
    _run_jobs()

    assert rows(AutomationRun, AutomationRun.id == run.id)[0].status == "succeeded"
    assert len(_tasks(owner["tenant_id"])) == 1


def test_a_disabled_module_records_no_runs_for_an_event(client: TestClient, seed: Seed, monkeypatch: pytest.MonkeyPatch) -> None:
    owner = seed.owner("eng-module-off")
    headers = _h(owner["access_token"])
    _rule(client, headers, trigger=CALL_MISSED)
    call_id = seed.call(owner["tenant_id"], status="missed", direction="inbound")
    monkeypatch.setattr(settings, "AUTOMATIONS_MODULE_ENABLED", False)

    assert _fire(CALL_MISSED, call_id, owner["tenant_id"]) == []
    assert _runs(owner["tenant_id"]) == []
