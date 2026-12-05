"""Action steps. Each step either finishes, reports that policy or the event refused it, or raises
RetryableStepError when a later attempt may succeed (a provider outage, say).

Sends go through the same policy as every other message: consent, the contact's address and the
daily frequency cap. A refusal is a blocked step, never a retry. The engine commits each step's work
before it moves on, so a retry never repeats a step that already succeeded.
"""

from __future__ import annotations

from collections.abc import Mapping
from datetime import timedelta
from typing import Any
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    AutomationStepStatusEnum,
    Contact,
    Lead,
    MessageChannelEnum,
    MessageStatusEnum,
    Task,
    TaskStatusEnum,
    User,
    UserNotification,
)
from app.services.activity_log import stage_activity
from app.services.automations import catalog
from app.services.automations.steps import RetryableStepError, StepContext, StepOutcome
from app.services.automations.templates import render
from app.services.messaging import MessageBlockedError, send_message

MAX_TITLE_CHARACTERS = 255
MAX_ACTIVITY_CHARACTERS = 255
MAX_NOTIFICATION_BODY_CHARACTERS = 2000


def _skipped(reason: str) -> StepOutcome:
    return StepOutcome(AutomationStepStatusEnum.SKIPPED, reason)


async def _send(
    db: AsyncSession,
    ctx: StepContext,
    *,
    channel: str,
    body: str,
    subject: str | None,
) -> StepOutcome:
    if ctx.contact is None:
        return _skipped("No contact is linked to this event")
    text = render(body, ctx.merge).strip()
    if not text:
        return _skipped("The message is empty once merge fields are filled in")
    rendered_subject = render(subject, ctx.merge).strip() if subject is not None else None
    if channel == MessageChannelEnum.EMAIL and not rendered_subject:
        return _skipped("The email subject is empty once merge fields are filled in")
    try:
        message = await send_message(
            db,
            tenant_id=ctx.tenant_id,
            contact=ctx.contact,
            channel=channel,
            body=text,
            subject=rendered_subject,
            moment=ctx.moment,
        )
    except MessageBlockedError as exc:
        return StepOutcome(AutomationStepStatusEnum.BLOCKED, str(exc))
    if message.status == MessageStatusEnum.FAILED:
        raise RetryableStepError(message.error or "The message could not be sent")
    return StepOutcome(AutomationStepStatusEnum.SUCCEEDED, f"Message {message.id} sent")


async def _send_sms(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    return await _send(db, ctx, channel=MessageChannelEnum.SMS, body=action["body"], subject=None)


async def _send_email(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    return await _send(db, ctx, channel=MessageChannelEnum.EMAIL, body=action["body"], subject=action["subject"])


async def _create_task(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    title = render(action["title"], ctx.merge).strip()[:MAX_TITLE_CHARACTERS]
    if not title:
        return _skipped("The task title is empty once merge fields are filled in")
    if action.get("assignee_user_id"):
        assignee = UUID(action["assignee_user_id"])
    elif action.get("assign_to_owner"):
        assignee = ctx.owner_id
    else:
        assignee = None
    due_in_hours = action.get("due_in_hours")
    due_at = ctx.moment + timedelta(hours=due_in_hours) if due_in_hours is not None else None
    deal_id = ctx.run.subject_id if ctx.run.subject_type == "deal" else None
    contact_id = ctx.contact.id if ctx.contact is not None else None
    task = Task(
        tenant_id=ctx.tenant_id,
        title=title,
        assignee_id=assignee,
        contact_id=contact_id,
        deal_id=deal_id,
        due_at=due_at,
        status=TaskStatusEnum.OPEN,
    )
    db.add(task)
    await db.flush()
    if contact_id is not None or deal_id is not None:
        stage_activity(
            db,
            tenant_id=ctx.tenant_id,
            kind="system",
            subject=f"Automation created the task '{title}'"[:MAX_ACTIVITY_CHARACTERS],
            contact_id=contact_id,
            deal_id=deal_id,
        )
    return StepOutcome(AutomationStepStatusEnum.SUCCEEDED, f"Task {task.id} created")


async def _update_field(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    target = action["target"]
    field = action["field"]
    value = action["value"]
    if target == "contact":
        if ctx.contact is None:
            return _skipped("No contact is linked to this event")
        record: Contact | Lead | None = ctx.contact
    else:
        if ctx.run.subject_type != "lead" or ctx.run.subject_id is None:
            return _skipped("No lead is linked to this event")
        record = await db.get(Lead, ctx.run.subject_id)
        if record is None or record.tenant_id != ctx.tenant_id:
            return _skipped("The lead no longer exists")
    if getattr(record, field) == value:
        return StepOutcome(AutomationStepStatusEnum.SUCCEEDED, f"{field} was already {value}")
    setattr(record, field, value)
    contact_id = ctx.contact.id if ctx.contact is not None else None
    deal_id = ctx.run.subject_id if ctx.run.subject_type == "deal" else None
    if contact_id is not None or deal_id is not None:
        stage_activity(
            db,
            tenant_id=ctx.tenant_id,
            kind="system",
            subject=f"Automation set {field} to {value}"[:MAX_ACTIVITY_CHARACTERS],
            contact_id=contact_id,
            deal_id=deal_id,
        )
    return StepOutcome(AutomationStepStatusEnum.SUCCEEDED, f"Set {target} {field} to {value}")


async def _notify_user(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    if action.get("user_id"):
        recipient_ids = [UUID(action["user_id"])]
    elif ctx.owner_id is not None:
        recipient_ids = [ctx.owner_id]
    else:
        return _skipped("There is no owner to notify")
    result = await db.execute(
        select(User.id).where(
            User.tenant_id == ctx.tenant_id,
            User.id.in_(recipient_ids),
            User.is_active.is_(True),
        )
    )
    active = set(result.scalars().all())
    if not active:
        return _skipped("The recipient is no longer an active staff member")
    title = render(action["title"], ctx.merge).strip()[:MAX_TITLE_CHARACTERS]
    body = render(action["body"], ctx.merge).strip()[:MAX_NOTIFICATION_BODY_CHARACTERS]
    if not title or not body:
        return _skipped("The notification is empty once merge fields are filled in")
    notified = [user_id for user_id in recipient_ids if user_id in active]
    for user_id in notified:
        db.add(
            UserNotification(
                tenant_id=ctx.tenant_id,
                user_id=user_id,
                run_id=ctx.run.id,
                title=title,
                body=body,
            )
        )
    await db.flush()
    return StepOutcome(AutomationStepStatusEnum.SUCCEEDED, f"Notified {len(notified)} staff member(s)")


_EXECUTORS = {
    catalog.SEND_SMS: _send_sms,
    catalog.SEND_EMAIL: _send_email,
    catalog.CREATE_TASK: _create_task,
    catalog.UPDATE_FIELD: _update_field,
    catalog.NOTIFY_USER: _notify_user,
}


async def execute_step(db: AsyncSession, ctx: StepContext, action: Mapping[str, Any]) -> StepOutcome:
    """Run one action. Raises RetryableStepError for a failure a retry may fix. Any other exception is a failure too."""
    executor = _EXECUTORS.get(action["type"])
    if executor is None:
        raise ValueError(f"Unknown action type: {action['type']}")
    return await executor(db, ctx, action)
