"""Automations: a fixed set of triggers, each running a fixed set of actions for the tenant.

A trigger fires after the change that caused it is committed, through run_trigger_safely. Each
enabled automation for the tenant and trigger runs in turn. Every action runs inside a savepoint,
so a database error in one action is rolled back without touching the trigger's own change. Every
run writes an AutomationRun row with its status and, when it failed, the reason. A failure never
propagates to the caller that fired the trigger.
"""

from __future__ import annotations

import logging
from datetime import timedelta
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.automation_run import AutomationRun, AutomationRunStatusEnum
from app.models.models import (
    Appointment,
    Automation,
    Call,
    Contact,
    Lead,
    MessageChannelEnum,
    MessageStatusEnum,
    Task,
    TaskStatusEnum,
)
from app.services.activity_log import stage_activity
from app.services.clock import utc_now
from app.services.messaging import MessageBlockedError, send_message

logger = logging.getLogger(__name__)

TRIGGER_CALL_ENDED = "call_ended"
TRIGGER_APPOINTMENT_CREATED = "appointment_created"
TRIGGER_LEAD_CREATED = "lead_created"
TRIGGER_CONTACT_CREATED = "contact_created"

# trigger name -> (entity type recorded on runs, model that holds the entity)
TRIGGERS: dict[str, tuple[str, type]] = {
    TRIGGER_CALL_ENDED: ("call", Call),
    TRIGGER_APPOINTMENT_CREATED: ("appointment", Appointment),
    TRIGGER_LEAD_CREATED: ("lead", Lead),
    TRIGGER_CONTACT_CREATED: ("contact", Contact),
}

ACTION_SEND_SMS = "send_sms"
ACTION_CREATE_TASK = "create_task"
ACTION_ADD_NOTE = "add_note_to_contact"
ACTION_TYPES: tuple[str, ...] = (ACTION_SEND_SMS, ACTION_CREATE_TASK, ACTION_ADD_NOTE)

MAX_ERROR_CHARACTERS = 500
MAX_SUBJECT_CHARACTERS = 255
NO_CONTACT_ERROR = "This record has no linked contact, so the action cannot run for it."

TriggerName = Literal["call_ended", "appointment_created", "lead_created", "contact_created"]
ActionType = Literal["send_sms", "create_task", "add_note_to_contact"]


class SendSmsParams(BaseModel):
    """Text to send to the contact over the workspace's SMS sender. Consent and frequency rules apply."""

    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=1000)


class CreateTaskParams(BaseModel):
    """A task for the contact. due_in_hours, when given, sets the due time from the moment the trigger fired."""

    model_config = ConfigDict(extra="forbid")
    title: str = Field(min_length=1, max_length=255)
    due_in_hours: int | None = Field(default=None, ge=0, le=8760)


class AddNoteParams(BaseModel):
    """A note on the contact's timeline."""

    model_config = ConfigDict(extra="forbid")
    body: str = Field(min_length=1, max_length=5000)


ACTION_PARAMS: dict[str, type[BaseModel]] = {
    ACTION_SEND_SMS: SendSmsParams,
    ACTION_CREATE_TASK: CreateTaskParams,
    ACTION_ADD_NOTE: AddNoteParams,
}


def validate_action(action_type: str, params: dict[str, Any]) -> dict[str, Any]:
    """The params for an action type, validated and normalised. Raises ValueError when they do not fit."""
    model = ACTION_PARAMS.get(action_type)
    if model is None:
        raise ValueError(f"Unknown action: {action_type}")
    return model.model_validate(params).model_dump()


class AutomationActionError(Exception):
    """An action could not run for an expected reason. The message is stored on the run."""


async def _entity_contact(db: AsyncSession, tenant_id: UUID, trigger: str, entity_id: UUID) -> UUID | None:
    """The contact the trigger's entity belongs to, or None. Loads the entity inside the tenant only."""
    _, model = TRIGGERS[trigger]
    if model is Contact:
        row = await db.execute(select(Contact.id).where(Contact.id == entity_id, Contact.tenant_id == tenant_id))
        return row.scalar_one_or_none()
    row = await db.execute(select(model.contact_id).where(model.id == entity_id, model.tenant_id == tenant_id))
    return row.scalar_one_or_none()


async def _require_contact(db: AsyncSession, tenant_id: UUID, contact_id: UUID | None) -> Contact:
    if contact_id is None:
        raise AutomationActionError(NO_CONTACT_ERROR)
    contact = (
        await db.execute(select(Contact).where(Contact.id == contact_id, Contact.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if contact is None:
        raise AutomationActionError(NO_CONTACT_ERROR)
    return contact


async def _action_send_sms(
    db: AsyncSession, automation: Automation, params: dict, contact_id: UUID | None, moment
) -> tuple[dict[str, Any], str | None]:
    contact = await _require_contact(db, automation.tenant_id, contact_id)
    try:
        message = await send_message(
            db,
            tenant_id=automation.tenant_id,
            contact=contact,
            channel=MessageChannelEnum.SMS,
            body=params["body"],
            moment=moment,
        )
    except MessageBlockedError as exc:
        raise AutomationActionError(f"The text was not sent: {exc}") from exc
    if message.status == MessageStatusEnum.FAILED:
        # The provider refused the text. The failed message is kept in the thread as a record, so the
        # runner returns the failure rather than raising, which would roll that record back.
        return {"message_id": str(message.id)}, message.error or "The text could not be delivered."
    return {"message_id": str(message.id)}, None


async def _action_create_task(
    db: AsyncSession, automation: Automation, params: dict, contact_id: UUID | None, moment
) -> tuple[dict[str, Any], str | None]:
    contact = await _require_contact(db, automation.tenant_id, contact_id)
    due_in = params.get("due_in_hours")
    task = Task(
        tenant_id=automation.tenant_id,
        contact_id=contact.id,
        title=params["title"],
        due_at=moment + timedelta(hours=due_in) if due_in is not None else None,
        status=TaskStatusEnum.OPEN,
    )
    db.add(task)
    await db.flush()
    return {"task_id": str(task.id)}, None


async def _action_add_note(
    db: AsyncSession, automation: Automation, params: dict, contact_id: UUID | None, moment
) -> tuple[dict[str, Any], str | None]:
    contact = await _require_contact(db, automation.tenant_id, contact_id)
    activity = stage_activity(
        db,
        tenant_id=automation.tenant_id,
        kind="note",
        subject=f"Automation: {automation.name}"[:MAX_SUBJECT_CHARACTERS],
        body=params["body"],
        contact_id=contact.id,
    )
    await db.flush()
    return {"activity_id": str(activity.id)}, None


_ACTION_RUNNERS = {
    ACTION_SEND_SMS: _action_send_sms,
    ACTION_CREATE_TASK: _action_create_task,
    ACTION_ADD_NOTE: _action_add_note,
}


def _error_text(exc: BaseException) -> str:
    text = str(exc).strip() or exc.__class__.__name__
    return text[:MAX_ERROR_CHARACTERS]


async def _run_one(
    db: AsyncSession,
    automation: Automation,
    *,
    trigger: str,
    entity_type: str,
    entity_id: UUID,
    contact_id: UUID | None,
    moment,
) -> AutomationRun:
    """Run one automation's action for one trigger event and record the outcome."""
    run = AutomationRun(
        tenant_id=automation.tenant_id,
        automation_id=automation.id,
        trigger=trigger,
        entity_type=entity_type,
        entity_id=entity_id,
        status=AutomationRunStatusEnum.SUCCESS,
        result={},
        started_at=moment,
    )
    db.add(run)
    action = automation.actions or {}
    action_type = action.get("type")
    try:
        runner = _ACTION_RUNNERS.get(action_type)
        if runner is None:
            raise AutomationActionError(f"Unknown action: {action_type}")
        params = validate_action(action_type, action.get("params") or {})
        async with db.begin_nested():
            result, failure = await runner(db, automation, params, contact_id, moment)
        run.result = result
        if failure is not None:
            run.status = AutomationRunStatusEnum.FAILED
            run.error = failure[:MAX_ERROR_CHARACTERS]
    except Exception as exc:  # noqa: BLE001 - every failure is recorded on the run, never raised
        run.status = AutomationRunStatusEnum.FAILED
        run.error = _error_text(exc)
        run.result = {}
        if not isinstance(exc, AutomationActionError):
            logger.exception("Automation %s action failed", automation.id)
    run.finished_at = utc_now()
    automation.executions = (automation.executions or 0) + 1
    automation.last_executed = moment
    await db.flush()
    return run


async def fire_trigger(db: AsyncSession, *, tenant_id: UUID, trigger: str, entity_id: UUID) -> list[AutomationRun]:
    """Run every enabled automation of the tenant for this trigger event. Commits the run rows.

    Raises ValueError for an unknown trigger. Action failures never raise: they are recorded on runs.
    """
    if trigger not in TRIGGERS:
        raise ValueError(f"Unknown trigger: {trigger}")
    entity_type, _ = TRIGGERS[trigger]
    moment = utc_now()
    contact_id = await _entity_contact(db, tenant_id, trigger, entity_id)
    automations = (
        await db.execute(
            select(Automation)
            .where(
                Automation.tenant_id == tenant_id,
                Automation.trigger == trigger,
                Automation.is_active.is_(True),
            )
            .order_by(Automation.created_at, Automation.id)
        )
    ).scalars().all()
    runs: list[AutomationRun] = []
    for automation in automations:
        runs.append(
            await _run_one(
                db,
                automation,
                trigger=trigger,
                entity_type=entity_type,
                entity_id=entity_id,
                contact_id=contact_id,
                moment=moment,
            )
        )
    await db.commit()
    return runs


async def run_trigger_safely(db: AsyncSession, *, tenant_id: UUID, trigger: str, entity_id: UUID) -> None:
    """The hook called from the existing request paths. It logs any failure and never raises."""
    try:
        await fire_trigger(db, tenant_id=tenant_id, trigger=trigger, entity_id=entity_id)
    except Exception:  # noqa: BLE001 - an automation must never fail the request that fired it
        logger.exception("Automation trigger %s failed for entity %s", trigger, entity_id)
        try:
            await db.rollback()
        except Exception:  # noqa: BLE001
            logger.exception("Rollback after automation trigger failure also failed")
