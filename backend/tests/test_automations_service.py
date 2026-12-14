"""Automation service: trigger firing, each action, failure recording and the never-fail-the-caller hook."""

import asyncio
from datetime import timedelta
from uuid import uuid4

import pytest
from fastapi.testclient import TestClient
from sqlalchemy import select
from sqlalchemy.orm import Session

from app.models.automation_run import AutomationRun
from app.models.models import (
    Activity,
    Automation,
    ConsentChannelEnum,
    ConsentStatusEnum,
    Contact,
    Lead,
    Message,
    MessageStatusEnum,
    Task,
)
from app.services import automations as svc
from app.services import messaging
from app.services.channels import ChannelError
from app.services.consent import record_consent
from app.services.clock import utc_now
from tests.messaging_fakes import RecordingChannel
from tests.support import Seed, run_db, sync_engine

BASE = "/api/v1/automations"
PHONE = "+15550123"


def _h(token: str) -> dict:
    return Seed.headers(token)


def _automation(client: TestClient, headers: dict, *, name: str, trigger: str, action_type: str, params: dict) -> str:
    response = client.post(
        BASE,
        json={"name": name, "trigger": trigger, "action_type": action_type, "action_params": params},
        headers=headers,
    )
    assert response.status_code == 201, response.text
    return response.json()["id"]


def _grant_sms(tenant_id, contact_id) -> None:
    async def work(db):
        await record_consent(
            db,
            tenant_id=tenant_id,
            contact_id=contact_id,
            channel=ConsentChannelEnum.SMS,
            status=ConsentStatusEnum.GRANTED,
            source="web form",
            evidence=None,
            recorded_by_user_id=None,
        )
        await db.commit()

    run_db(work)


def _fire(tenant_id, trigger: str, entity_id) -> list[tuple[str, str | None, str]]:
    """Fire a trigger and return (status, error, automation id) for each run it wrote."""

    async def work(db):
        runs = await svc.fire_trigger(db, tenant_id=tenant_id, trigger=trigger, entity_id=entity_id)
        return [(run.status, run.error, str(run.automation_id)) for run in runs]

    return run_db(work)


def _lead(tenant_id, contact_id=None):
    with Session(sync_engine) as session:
        lead = Lead(tenant_id=tenant_id, first_name="Grace", contact_id=contact_id, phone=PHONE)
        session.add(lead)
        session.commit()
        return lead.id


def _call(seed: Seed, tenant_id, contact_id) -> object:
    return seed.call(tenant_id, contact_id=contact_id)


def _appointment(seed: Seed, tenant_id, contact_id) -> object:
    return seed.appointment(tenant_id, contact_id)


@pytest.fixture
def sms_channel(monkeypatch) -> RecordingChannel:
    fake = RecordingChannel()

    async def build(db, tenant_id, channel_name):
        return fake

    monkeypatch.setattr(messaging, "build_channel", build)
    return fake


def test_contact_created_runs_add_note_to_the_contact_timeline(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-note")
    headers = _h(owner["access_token"])
    automation_id = _automation(
        client, headers, name="Note on new contact", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Added by automation"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs == [("success", None, automation_id)]
    with sync_engine.connect() as connection:
        notes = connection.execute(
            select(Activity.kind, Activity.body, Activity.subject).where(Activity.contact_id == contact_id)
        ).all()
        stored = connection.execute(
            select(AutomationRun.status, AutomationRun.result, AutomationRun.entity_type).where(
                AutomationRun.automation_id == automation_id
            )
        ).one()
        executions = connection.execute(select(Automation.executions, Automation.last_executed).where(Automation.id == automation_id)).one()
    assert notes == [("note", "Added by automation", "Automation: Note on new contact")]
    assert stored.status == "success"
    assert stored.result["activity_id"]
    assert stored.entity_type == "contact"
    assert executions.executions == 1
    assert executions.last_executed is not None


def test_appointment_created_runs_create_task_with_a_due_time(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-task")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Prep task", trigger="appointment_created",
        action_type="create_task", params={"title": "Prepare the file", "due_in_hours": 3},
    )
    contact_id = seed.contact(owner["tenant_id"])
    appointment_id = _appointment(seed, owner["tenant_id"], contact_id)
    before = utc_now()

    runs = _fire(owner["tenant_id"], "appointment_created", appointment_id)

    assert [status for status, _, _ in runs] == ["success"]
    with sync_engine.connect() as connection:
        task = connection.execute(
            select(Task.title, Task.status, Task.due_at).where(Task.contact_id == contact_id)
        ).one()
    assert task.title == "Prepare the file"
    assert task.status == "open"
    assert before + timedelta(hours=2, minutes=59) <= task.due_at <= utc_now() + timedelta(hours=3)


def test_create_task_without_a_due_time_leaves_it_empty(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-task-nodue")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Welcome task", trigger="contact_created",
        action_type="create_task", params={"title": "Welcome call"},
    )
    contact_id = seed.contact(owner["tenant_id"])

    assert [status for status, _, _ in _fire(owner["tenant_id"], "contact_created", contact_id)] == ["success"]
    with sync_engine.connect() as connection:
        due_at = connection.execute(select(Task.due_at).where(Task.contact_id == contact_id)).scalar_one()
    assert due_at is None


def test_lead_created_sends_a_text_to_the_leads_linked_contact(client: TestClient, seed: Seed, sms_channel) -> None:
    owner = seed.owner("svc-lead-sms")
    headers = _h(owner["access_token"])
    automation_id = _automation(
        client, headers, name="Lead text", trigger="lead_created",
        action_type="send_sms", params={"body": "Thanks for your interest"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)
    _grant_sms(owner["tenant_id"], contact_id)
    lead_id = _lead(owner["tenant_id"], contact_id=contact_id)

    runs = _fire(owner["tenant_id"], "lead_created", lead_id)

    assert runs == [("success", None, automation_id)]
    assert sms_channel.sent == [(PHONE, "Thanks for your interest", None)]
    with sync_engine.connect() as connection:
        stored = connection.execute(select(Message.status, Message.body)).one()
    assert stored == (MessageStatusEnum.SENT, "Thanks for your interest")


def test_a_lead_without_a_contact_cannot_be_texted_and_the_run_says_why(
    client: TestClient, seed: Seed, sms_channel
) -> None:
    owner = seed.owner("svc-lead-nocontact")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Lead text", trigger="lead_created",
        action_type="send_sms", params={"body": "Hello"},
    )
    lead_id = _lead(owner["tenant_id"], contact_id=None)

    runs = _fire(owner["tenant_id"], "lead_created", lead_id)

    assert runs[0][0] == "failed"
    assert runs[0][1] == svc.NO_CONTACT_ERROR
    assert sms_channel.sent == []


def test_call_ended_adds_a_note_for_the_call_contact(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-call")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Call note", trigger="call_ended",
        action_type="add_note_to_contact", params={"body": "Call finished"},
    )
    contact_id = seed.contact(owner["tenant_id"])
    call_id = _call(seed, owner["tenant_id"], contact_id)

    runs = _fire(owner["tenant_id"], "call_ended", call_id)

    assert [status for status, _, _ in runs] == ["success"]
    with sync_engine.connect() as connection:
        bodies = connection.execute(select(Activity.body).where(Activity.contact_id == contact_id)).scalars().all()
    assert bodies == ["Call finished"]


def test_a_call_without_a_contact_fails_the_contact_action_with_a_reason(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-call-anon")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Call note", trigger="call_ended",
        action_type="add_note_to_contact", params={"body": "Call finished"},
    )
    call_id = _call(seed, owner["tenant_id"], None)

    runs = _fire(owner["tenant_id"], "call_ended", call_id)

    assert runs[0][0] == "failed"
    assert runs[0][1] == svc.NO_CONTACT_ERROR


def test_send_sms_to_a_contact_without_consent_is_refused_and_recorded(
    client: TestClient, seed: Seed, sms_channel
) -> None:
    owner = seed.owner("svc-sms-consent")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Text", trigger="contact_created",
        action_type="send_sms", params={"body": "Welcome"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs[0][0] == "failed"
    assert "No consent is recorded" in runs[0][1]
    assert sms_channel.sent == []


def test_a_provider_refusal_fails_the_run_and_keeps_the_failed_message(
    client: TestClient, seed: Seed, monkeypatch
) -> None:
    owner = seed.owner("svc-sms-provider")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Text", trigger="contact_created",
        action_type="send_sms", params={"body": "Welcome"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)
    _grant_sms(owner["tenant_id"], contact_id)
    failing = RecordingChannel(error=ChannelError("Carrier rejected the number"))

    async def build(db, tenant_id, channel_name):
        return failing

    monkeypatch.setattr(messaging, "build_channel", build)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs[0][0] == "failed"
    assert runs[0][1] == "Carrier rejected the number"
    with sync_engine.connect() as connection:
        stored = connection.execute(select(Message.status, Message.error)).one()
    assert stored == (MessageStatusEnum.FAILED, "Carrier rejected the number")


def test_send_sms_without_provider_setup_fails_with_the_setup_message(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("svc-sms-unconfigured")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Text", trigger="contact_created",
        action_type="send_sms", params={"body": "Welcome"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)
    _grant_sms(owner["tenant_id"], contact_id)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs[0][0] == "failed"
    assert runs[0][1].startswith("Twilio is not connected")


def test_one_failing_automation_does_not_stop_the_others(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-isolation")
    headers = _h(owner["access_token"])
    failing_id = _automation(
        client, headers, name="Refused text", trigger="contact_created",
        action_type="send_sms", params={"body": "Welcome"},
    )
    passing_id = _automation(
        client, headers, name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Recorded"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    by_automation = {automation: status for status, _, automation in runs}
    assert by_automation == {failing_id: "failed", passing_id: "success"}


def test_an_unexpected_exception_is_recorded_on_the_run(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("svc-unexpected")
    headers = _h(owner["access_token"])
    automation_id = _automation(
        client, headers, name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Recorded"},
    )
    contact_id = seed.contact(owner["tenant_id"])

    async def explode(db, automation, params, contact_id, moment):
        raise RuntimeError("")

    monkeypatch.setitem(svc._ACTION_RUNNERS, svc.ACTION_ADD_NOTE, explode)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs == [("failed", "RuntimeError", automation_id)]
    with sync_engine.connect() as connection:
        assert connection.execute(select(Activity.id).where(Activity.contact_id == contact_id)).first() is None


def test_an_error_text_is_capped_to_the_stored_length(client: TestClient, seed: Seed, monkeypatch) -> None:
    owner = seed.owner("svc-long-error")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Recorded"},
    )
    contact_id = seed.contact(owner["tenant_id"])

    async def explode(db, automation, params, contact_id, moment):
        raise RuntimeError("x" * 900)

    monkeypatch.setitem(svc._ACTION_RUNNERS, svc.ACTION_ADD_NOTE, explode)

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert len(runs[0][1]) == svc.MAX_ERROR_CHARACTERS


def test_a_stored_action_that_no_longer_validates_fails_its_run(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-stale")
    headers = _h(owner["access_token"])
    automation_id = _automation(
        client, headers, name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Recorded"},
    )
    with sync_engine.begin() as connection:
        connection.execute(
            Automation.__table__.update()
            .where(Automation.id == automation_id)
            .values(actions={"type": "add_note_to_contact", "params": {}})
        )
    contact_id = seed.contact(owner["tenant_id"])

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs[0][0] == "failed"
    assert "body" in runs[0][1]


def test_a_stored_action_of_an_unknown_type_fails_its_run(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-unknown-type")
    headers = _h(owner["access_token"])
    automation_id = _automation(
        client, headers, name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Recorded"},
    )
    with sync_engine.begin() as connection:
        connection.execute(
            Automation.__table__.update()
            .where(Automation.id == automation_id)
            .values(actions={"params": {}})
        )
    contact_id = seed.contact(owner["tenant_id"])

    runs = _fire(owner["tenant_id"], "contact_created", contact_id)

    assert runs == [("failed", "Unknown action: None", automation_id)]


def test_disabled_automations_and_other_triggers_do_not_run(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-skip")
    headers = _h(owner["access_token"])
    disabled_id = _automation(
        client, headers, name="Off", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Never"},
    )
    client.post(f"{BASE}/{disabled_id}/disable", headers=headers)
    _automation(
        client, headers, name="Other trigger", trigger="lead_created",
        action_type="add_note_to_contact", params={"body": "Never"},
    )
    contact_id = seed.contact(owner["tenant_id"])

    assert _fire(owner["tenant_id"], "contact_created", contact_id) == []


def test_automations_of_another_tenant_never_run(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-tenant-a")
    other = seed.owner("svc-tenant-b")
    _automation(
        client, _h(other["access_token"]), name="Theirs", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Theirs"},
    )
    contact_id = seed.contact(owner["tenant_id"])

    assert _fire(owner["tenant_id"], "contact_created", contact_id) == []
    assert _fire(other["tenant_id"], "contact_created", contact_id)[0][0] == "failed"


def test_an_entity_of_another_tenant_has_no_contact_for_this_tenant(client: TestClient, seed: Seed) -> None:
    owner = seed.owner("svc-foreign-entity")
    other = seed.owner("svc-foreign-owner")
    _automation(
        client, _h(owner["access_token"]), name="Note", trigger="contact_created",
        action_type="add_note_to_contact", params={"body": "Mine"},
    )
    foreign_contact = seed.contact(other["tenant_id"])

    runs = _fire(owner["tenant_id"], "contact_created", foreign_contact)

    assert runs[0][0] == "failed"
    assert runs[0][1] == svc.NO_CONTACT_ERROR
    with sync_engine.connect() as connection:
        assert connection.execute(select(Activity.id).where(Activity.tenant_id == owner["tenant_id"])).first() is None


def test_a_call_linked_to_another_tenants_contact_cannot_text_or_note_that_contact(
    client: TestClient, seed: Seed
) -> None:
    owner = seed.owner("svc-cross-call")
    other = seed.owner("svc-cross-contact")
    _automation(
        client, _h(owner["access_token"]), name="Note", trigger="call_ended",
        action_type="add_note_to_contact", params={"body": "Mine"},
    )
    foreign_contact = seed.contact(other["tenant_id"])
    call_id = _call(seed, owner["tenant_id"], foreign_contact)

    runs = _fire(owner["tenant_id"], "call_ended", call_id)

    assert runs[0][0] == "failed"
    assert runs[0][1] == svc.NO_CONTACT_ERROR
    with sync_engine.connect() as connection:
        assert connection.execute(select(Activity.id).where(Activity.contact_id == foreign_contact)).first() is None


def test_an_unknown_trigger_is_rejected_before_anything_runs() -> None:
    async def work(db):
        with pytest.raises(ValueError, match="Unknown trigger"):
            await svc.fire_trigger(db, tenant_id=uuid4(), trigger="invoice_paid", entity_id=uuid4())

    run_db(work)


def test_the_hook_swallows_failures_and_rolls_back(monkeypatch) -> None:
    async def broken(db, **kwargs):
        raise RuntimeError("database is down")

    monkeypatch.setattr(svc, "fire_trigger", broken)
    rolled_back = []

    class FakeSession:
        async def rollback(self):
            rolled_back.append(True)

    asyncio.run(svc.run_trigger_safely(FakeSession(), tenant_id=uuid4(), trigger="contact_created", entity_id=uuid4()))
    assert rolled_back == [True]


def test_the_hook_survives_a_failed_rollback_too(monkeypatch) -> None:
    async def broken(db, **kwargs):
        raise RuntimeError("database is down")

    monkeypatch.setattr(svc, "fire_trigger", broken)

    class BrokenSession:
        async def rollback(self):
            raise RuntimeError("connection gone")

    asyncio.run(svc.run_trigger_safely(BrokenSession(), tenant_id=uuid4(), trigger="contact_created", entity_id=uuid4()))


def test_a_failed_automation_does_not_fail_the_request_that_fired_it(client: TestClient, seed: Seed, monkeypatch) -> None:
    """The hook runs after the caller's own commit, so an automation failure cannot undo or fail that change."""
    owner = seed.owner("svc-caller-safe")
    headers = _h(owner["access_token"])
    _automation(
        client, headers, name="Text", trigger="contact_created",
        action_type="send_sms", params={"body": "Welcome"},
    )
    contact_id = seed.contact(owner["tenant_id"], phone=PHONE)

    async def explode(db, **kwargs):
        raise RuntimeError("automation engine crashed")

    monkeypatch.setattr(svc, "fire_trigger", explode)

    async def caller(db):
        await svc.run_trigger_safely(db, tenant_id=owner["tenant_id"], trigger="contact_created", entity_id=contact_id)
        return "request completed"

    assert run_db(caller) == "request completed"
    with sync_engine.connect() as connection:
        assert connection.execute(select(Contact.id).where(Contact.id == contact_id)).scalar_one() == contact_id


def test_validate_action_accepts_each_action_and_rejects_the_rest() -> None:
    assert svc.validate_action("send_sms", {"body": "Hi"}) == {"body": "Hi"}
    assert svc.validate_action("create_task", {"title": "Call back"}) == {"title": "Call back", "due_in_hours": None}
    assert svc.validate_action("add_note_to_contact", {"body": "Note"}) == {"body": "Note"}
    with pytest.raises(ValueError, match="Unknown action"):
        svc.validate_action("delete_everything", {})
    with pytest.raises(ValueError):
        svc.validate_action("create_task", {"title": "x", "due_in_hours": 9000})
