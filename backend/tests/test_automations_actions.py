"""Action steps, one outcome at a time: each action's skip, refusal, retry and success branch.

Outcomes that depend on stored rows (a staff member's status, a lead in another workspace, a contact's field)
run against the test database. The rest run without a session, because the step decides them before it reads
anything. The engine and API tests cover the same actions end to end.
"""

import asyncio
from datetime import timedelta
from types import SimpleNamespace
from uuid import UUID, uuid4

import pytest
from fastapi.testclient import TestClient

from app.models.models import (
    AutomationStepStatusEnum,
    Contact,
    Lead,
    MessageStatusEnum,
    Task,
    User,
    UserNotification,
)
from app.services.automations import actions
from app.services.automations.steps import RetryableStepError, StepContext
from app.services.messaging import MessageBlockedError
from tests.support import Seed, rows, run_db, utc_now_naive

SKIPPED = AutomationStepStatusEnum.SKIPPED
BLOCKED = AutomationStepStatusEnum.BLOCKED
SUCCEEDED = AutomationStepStatusEnum.SUCCEEDED


def _run(subject_type: str | None = "lead", subject_id: UUID | None = None) -> SimpleNamespace:
    return SimpleNamespace(id=uuid4(), subject_type=subject_type, subject_id=subject_id)


def _ctx(
    *,
    contact=None,
    owner_id: UUID | None = None,
    merge: dict | None = None,
    run: SimpleNamespace | None = None,
    tenant_id: UUID | None = None,
    moment=None,
) -> StepContext:
    return StepContext(
        tenant_id=tenant_id or uuid4(),
        run=run or _run(),
        contact=contact,
        owner_id=owner_id,
        merge=merge or {},
        moment=moment or utc_now_naive(),
    )


def _without_a_session(ctx: StepContext, action: dict):
    """Run a step that decides its outcome before it touches the database."""
    return asyncio.run(actions.execute_step(None, ctx, action))


def _with_a_session(step):
    """Run one step against the test database, commit what it staged, and return its outcome."""

    async def work(db):
        outcome = await step(db)
        await db.commit()
        return outcome

    return run_db(work)


def test_an_sms_step_has_nobody_to_text_without_a_linked_contact() -> None:
    outcome = _without_a_session(_ctx(), {"type": "send_sms", "body": "Hi"})
    assert outcome.status == SKIPPED
    assert outcome.detail == "No contact is linked to this event"


def test_an_sms_whose_merge_fields_come_out_empty_is_skipped_not_sent() -> None:
    contact = SimpleNamespace(id=uuid4())
    outcome = _without_a_session(
        _ctx(contact=contact, merge={"contact": {}}),
        {"type": "send_sms", "body": "{{contact.first_name}}"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The message is empty once merge fields are filled in"


def test_an_email_whose_subject_comes_out_empty_is_skipped_not_sent() -> None:
    contact = SimpleNamespace(id=uuid4(), email="ada@example.com")
    outcome = _without_a_session(
        _ctx(contact=contact, merge={"contact": {"email": None}}),
        {"type": "send_email", "subject": "{{contact.email}}", "body": "Hello"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The email subject is empty once merge fields are filled in"


def test_a_send_refused_by_policy_is_recorded_as_blocked(monkeypatch: pytest.MonkeyPatch) -> None:
    async def refuse(*args, **kwargs):
        raise MessageBlockedError("No consent is recorded to contact the person by sms")

    monkeypatch.setattr(actions, "send_message", refuse)
    outcome = _without_a_session(_ctx(contact=SimpleNamespace(id=uuid4())), {"type": "send_sms", "body": "Hi"})
    assert outcome.status == BLOCKED
    assert outcome.detail == "No consent is recorded to contact the person by sms"


@pytest.mark.parametrize(
    ("provider_error", "expected"),
    [
        ("Carrier rejected the message", "Carrier rejected the message"),
        (None, "The message could not be sent"),
    ],
)
def test_a_provider_failure_is_retried_with_the_provider_reason(
    monkeypatch: pytest.MonkeyPatch, provider_error: str | None, expected: str
) -> None:
    async def fail(*args, **kwargs):
        return SimpleNamespace(id=uuid4(), status=MessageStatusEnum.FAILED, error=provider_error)

    monkeypatch.setattr(actions, "send_message", fail)
    with pytest.raises(RetryableStepError) as raised:
        _without_a_session(_ctx(contact=SimpleNamespace(id=uuid4())), {"type": "send_sms", "body": "Hi"})
    assert str(raised.value) == expected


def test_a_sent_message_is_recorded_with_its_id(monkeypatch: pytest.MonkeyPatch) -> None:
    message_id = uuid4()

    async def send(*args, **kwargs):
        return SimpleNamespace(id=message_id, status=MessageStatusEnum.SENT, error=None)

    monkeypatch.setattr(actions, "send_message", send)
    outcome = _without_a_session(_ctx(contact=SimpleNamespace(id=uuid4())), {"type": "send_sms", "body": "Hi"})
    assert outcome.status == SUCCEEDED
    assert outcome.detail == f"Message {message_id} sent"


def test_a_task_whose_title_is_empty_after_merge_fields_is_skipped() -> None:
    outcome = _without_a_session(
        _ctx(merge={"contact": {}}),
        {"type": "create_task", "title": "{{contact.first_name}}"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The task title is empty once merge fields are filled in"


def test_a_lead_update_on_a_run_that_is_not_about_a_lead_is_skipped() -> None:
    outcome = _without_a_session(
        _ctx(run=_run("deal", uuid4())),
        {"type": "update_field", "target": "lead", "field": "status", "value": "contacted"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "No lead is linked to this event"


def test_a_contact_update_without_a_contact_is_skipped() -> None:
    outcome = _without_a_session(
        _ctx(),
        {"type": "update_field", "target": "contact", "field": "priority", "value": "high"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "No contact is linked to this event"


def test_a_notification_to_the_owner_is_skipped_when_the_event_has_no_owner() -> None:
    outcome = _without_a_session(
        _ctx(owner_id=None),
        {"type": "notify_user", "notify_owner": True, "title": "Hi", "body": "There"},
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "There is no owner to notify"


def test_an_action_type_nobody_registered_is_an_error_not_a_silent_success() -> None:
    with pytest.raises(ValueError, match="Unknown action type: launch_rocket"):
        _without_a_session(_ctx(), {"type": "launch_rocket"})


def test_a_lead_update_cannot_reach_a_lead_in_another_workspace(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-lead-a")
    other = seed.owner("act-lead-b")
    created = client.post(
        "/api/v1/leads",
        json={"first_name": "Grace"},
        headers=Seed.headers(other["access_token"]),
    )
    assert created.status_code == 201, created.text
    lead_id = UUID(created.json()["id"])
    original_status = created.json()["status"]

    ctx = _ctx(tenant_id=owner["tenant_id"], run=_run("lead", lead_id))
    outcome = _with_a_session(
        lambda db: actions.execute_step(
            db, ctx, {"type": "update_field", "target": "lead", "field": "status", "value": "contacted"}
        )
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The lead no longer exists"
    (lead,) = rows(Lead, Lead.id == lead_id)
    assert lead.status == original_status


def test_a_lead_update_for_a_lead_that_no_longer_exists_is_skipped(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-lead-gone")
    ctx = _ctx(tenant_id=owner["tenant_id"], run=_run("lead", uuid4()))
    outcome = _with_a_session(
        lambda db: actions.execute_step(
            db, ctx, {"type": "update_field", "target": "lead", "field": "status", "value": "contacted"}
        )
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The lead no longer exists"


def test_a_contact_field_is_set_once_and_a_repeat_changes_nothing(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-contact")
    contact_id = seed.contact(owner["tenant_id"], first_name="Ada")
    action = {"type": "update_field", "target": "contact", "field": "priority", "value": "high"}

    def step_for(db):
        async def inner():
            contact = await db.get(Contact, contact_id)
            ctx = _ctx(tenant_id=owner["tenant_id"], contact=contact)
            return await actions.execute_step(db, ctx, action)

        return inner()

    first = _with_a_session(step_for)
    assert first.status == SUCCEEDED
    assert first.detail == "Set contact priority to high"
    (contact,) = rows(Contact, Contact.id == contact_id)
    assert contact.priority == "high"

    second = _with_a_session(step_for)
    assert second.status == SUCCEEDED
    assert second.detail == "priority was already high"


def test_a_task_can_be_given_to_a_named_staff_member_with_a_due_time(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-task")
    member_email = seed.member(owner["tenant_id"], "receptionist", "act-task")
    (member,) = rows(User, User.email == member_email)
    moment = utc_now_naive()
    ctx = _ctx(tenant_id=owner["tenant_id"], moment=moment)

    outcome = _with_a_session(
        lambda db: actions.execute_step(
            db,
            ctx,
            {"type": "create_task", "title": "Call Ada", "assignee_user_id": str(member.id), "due_in_hours": 3},
        )
    )
    assert outcome.status == SUCCEEDED
    (task,) = rows(Task, Task.tenant_id == owner["tenant_id"])
    assert task.title == "Call Ada"
    assert task.assignee_id == member.id
    assert task.due_at == moment + timedelta(hours=3)


def test_a_notification_is_not_written_for_an_inactive_recipient(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-inactive")
    seed.set_user_active_by_email(owner["email"], False)
    ctx = _ctx(tenant_id=owner["tenant_id"], owner_id=owner["user_id"])

    outcome = _with_a_session(
        lambda db: actions.execute_step(
            db, ctx, {"type": "notify_user", "notify_owner": True, "title": "Hi", "body": "There"}
        )
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The recipient is no longer an active staff member"
    assert rows(UserNotification, UserNotification.tenant_id == owner["tenant_id"]) == []


def test_a_notification_whose_text_comes_out_empty_is_skipped(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("act-blank-note")
    ctx = _ctx(tenant_id=owner["tenant_id"], owner_id=owner["user_id"], merge={"contact": {}})

    outcome = _with_a_session(
        lambda db: actions.execute_step(
            db,
            ctx,
            {"type": "notify_user", "notify_owner": True, "title": "{{contact.first_name}}", "body": "There"},
        )
    )
    assert outcome.status == SKIPPED
    assert outcome.detail == "The notification is empty once merge fields are filled in"
    assert rows(UserNotification, UserNotification.tenant_id == owner["tenant_id"]) == []
