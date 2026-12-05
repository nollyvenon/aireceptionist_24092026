"""Facts about one record, gathered for a copilot prompt.

Only the fields listed here are read. Custom fields, notes and internal messages are never sent to the
provider. Every read is scoped to the caller's workspace, so another workspace's record is "not found".
Each subject returns its text and the personal values that the redactor must catch by value.
"""

from __future__ import annotations

from dataclasses import dataclass
from datetime import datetime, timezone
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Activity,
    Call,
    Company,
    Contact,
    Conversation,
    Deal,
    Lead,
    Message,
    Pipeline,
    Task,
    TaskStatusEnum,
)
from app.services.clock import utc_now
from app.services.copilot_errors import CopilotNotFound, CopilotNothingToSend
from app.services.pii_redaction import EMAIL, ORGANISATION, PERSON, PHONE

MAX_CONTEXT_CHARACTERS = 12000
MAX_TRANSCRIPT_CHARACTERS = 8000
MAX_THREAD_MESSAGES = 20
MAX_MESSAGE_CHARACTERS = 1000
MAX_ENTRY_CHARACTERS = 300
MAX_ACTIVITIES = 10
MAX_OPEN_TASKS = 5
MAX_RECENT_CALLS = 5


@dataclass(frozen=True)
class Subject:
    """The text of a prompt and the personal values the redactor must replace wherever they appear."""

    text: str
    known: tuple[tuple[str, str | None], ...]


def _when(value: datetime | None) -> str:
    return value.strftime("%Y-%m-%d %H:%M") if value else "unknown"


def _or_none(value: object) -> str:
    return "none" if value in (None, "") else str(value)


def _name(first: str | None, last: str | None) -> str:
    return " ".join(part for part in (first, last) if part) or "none"


def _clip_head(text: str, limit: int) -> str:
    return text if len(text) <= limit else text[:limit]


def _clip_tail(text: str, limit: int) -> str:
    """Keep the end of a long transcript or thread, where the outcome usually is."""
    return text if len(text) <= limit else text[-limit:]


def _contact_known(contact: Contact | None) -> list[tuple[str, str | None]]:
    if contact is None:
        return []
    return [
        (PERSON, contact.first_name),
        (PERSON, contact.last_name),
        (EMAIL, contact.email),
        (PHONE, contact.phone),
    ]


async def _contact(db: AsyncSession, tenant_id: UUID, contact_id: UUID | None) -> Contact | None:
    if contact_id is None:
        return None
    result = await db.execute(select(Contact).where(Contact.id == contact_id, Contact.tenant_id == tenant_id))
    return result.scalar_one_or_none()


async def _contact_history(db: AsyncSession, tenant_id: UUID, contact_id: UUID | None) -> list[str]:
    """Recent logged activity and call summaries for the contact, or a line saying there are none."""
    if contact_id is None:
        return ["Recent activity: none recorded (no contact linked)."]
    activities = (
        await db.execute(
            select(Activity)
            .where(Activity.tenant_id == tenant_id, Activity.contact_id == contact_id)
            .order_by(Activity.created_at.desc(), Activity.id)
            .limit(MAX_ACTIVITIES)
        )
    ).scalars().all()
    calls = (
        await db.execute(
            select(Call)
            .where(Call.tenant_id == tenant_id, Call.contact_id == contact_id, Call.summary.isnot(None))
            .order_by(Call.started_at.desc(), Call.id)
            .limit(MAX_RECENT_CALLS)
        )
    ).scalars().all()
    lines = ["Recent activity:"]
    if activities:
        for item in activities:
            text = " — ".join(part for part in (item.subject, _clip_head(item.body or "", MAX_ENTRY_CHARACTERS)) if part)
            lines.append(f"- {_when(item.created_at)} {item.kind}: {text or 'no detail'}")
    else:
        lines.append("- none recorded")
    lines.append("Recent calls:")
    if calls:
        for call in calls:
            lines.append(f"- {_when(call.started_at)} ({call.call_outcome or 'no outcome'}): {_clip_head(call.summary or '', MAX_ENTRY_CHARACTERS)}")
    else:
        lines.append("- none with a summary")
    return lines


async def lead_subject(db: AsyncSession, tenant_id: UUID, lead_id: UUID) -> Subject:
    result = await db.execute(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id))
    lead = result.scalar_one_or_none()
    if lead is None:
        raise CopilotNotFound("Lead not found")
    score = lead.score_override if lead.score_override is not None else lead.score
    factors = "; ".join(f"{item['rule']} (+{item['points']})" for item in lead.score_factors or [])
    lines = [
        "Record type: lead",
        f"Name: {_name(lead.first_name, lead.last_name)}",
        f"Company: {_or_none(lead.company_name)}",
        f"Email: {_or_none(lead.email)}",
        f"Phone: {_or_none(lead.phone)}",
        f"Status: {lead.status}",
        f"Score: {score} (rule factors: {factors or 'none'})",
        f"Source: {_or_none(lead.source)}",
        f"Created: {_when(lead.created_at)}",
    ]
    contact = await _contact(db, tenant_id, lead.contact_id)
    lines += await _contact_history(db, tenant_id, lead.contact_id)
    known = [
        (PERSON, lead.first_name),
        (PERSON, lead.last_name),
        (EMAIL, lead.email),
        (PHONE, lead.phone),
        (ORGANISATION, lead.company_name),
        *_contact_known(contact),
    ]
    return Subject(text=_clip_head("\n".join(lines), MAX_CONTEXT_CHARACTERS), known=tuple(known))


async def deal_subject(db: AsyncSession, tenant_id: UUID, deal_id: UUID) -> Subject:
    result = await db.execute(select(Deal).where(Deal.id == deal_id, Deal.tenant_id == tenant_id))
    deal = result.scalar_one_or_none()
    if deal is None:
        raise CopilotNotFound("Deal not found")
    pipeline = (
        await db.execute(select(Pipeline).where(Pipeline.id == deal.pipeline_id, Pipeline.tenant_id == tenant_id))
    ).scalar_one_or_none()
    stage_name = deal.stage_key
    for stage in (pipeline.stages if pipeline else None) or []:
        if stage.get("key") == deal.stage_key:
            stage_name = stage.get("name", deal.stage_key)
    history = deal.stage_history or []
    days_in_stage = "unknown"
    if history and history[-1].get("at"):
        entered = datetime.fromisoformat(history[-1]["at"])
        if entered.tzinfo is not None:
            entered = entered.astimezone(timezone.utc).replace(tzinfo=None)
        days_in_stage = str((utc_now() - entered).days)

    contact = await _contact(db, tenant_id, deal.contact_id)
    company = None
    if deal.company_id is not None:
        company = (
            await db.execute(select(Company).where(Company.id == deal.company_id, Company.tenant_id == tenant_id))
        ).scalar_one_or_none()
    tasks = (
        await db.execute(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.deal_id == deal.id, Task.status == TaskStatusEnum.OPEN)
            .order_by(Task.due_at.asc().nulls_last(), Task.id)
            .limit(MAX_OPEN_TASKS)
        )
    ).scalars().all()
    activities = (
        await db.execute(
            select(Activity)
            .where(Activity.tenant_id == tenant_id, Activity.deal_id == deal.id)
            .order_by(Activity.created_at.desc(), Activity.id)
            .limit(MAX_ACTIVITIES)
        )
    ).scalars().all()

    amount = f"{deal.amount} {deal.currency}" if deal.amount is not None else "not set"
    lines = [
        "Record type: deal",
        f"Title: {deal.title}",
        f"Status: {deal.status}",
        f"Stage: {stage_name} (days in this stage: {days_in_stage})",
        f"Amount: {amount}",
        f"Probability: {deal.probability}%",
        f"Expected close: {_or_none(deal.expected_close_date)}",
        f"Lost reason: {_or_none(deal.lost_reason)}",
        f"Contact: {_name(contact.first_name, contact.last_name) if contact else 'none'}",
        f"Company: {_or_none(company.name if company else None)}",
        "Open tasks:",
    ]
    lines += [f"- {task.title} (due {_when(task.due_at)})" for task in tasks] or ["- none"]
    lines.append("Recent activity:")
    for item in activities:
        text = " — ".join(part for part in (item.subject, _clip_head(item.body or "", MAX_ENTRY_CHARACTERS)) if part)
        lines.append(f"- {_when(item.created_at)} {item.kind}: {text or 'no detail'}")
    if not activities:
        lines.append("- none recorded")
    known = [
        *_contact_known(contact),
        (ORGANISATION, company.name if company else None),
    ]
    return Subject(text=_clip_head("\n".join(lines), MAX_CONTEXT_CHARACTERS), known=tuple(known))


async def call_subject(db: AsyncSession, tenant_id: UUID, call_id: UUID) -> Subject:
    result = await db.execute(select(Call).where(Call.id == call_id, Call.tenant_id == tenant_id))
    call = result.scalar_one_or_none()
    if call is None:
        raise CopilotNotFound("Call not found")
    if not call.transcript or not call.transcript.strip():
        raise CopilotNothingToSend("This call has no transcript to summarize.")
    contact = await _contact(db, tenant_id, call.contact_id)
    lines = [
        "Record type: call",
        f"Direction: {_or_none(call.direction)}",
        f"Started: {_when(call.started_at)}",
        f"Duration (seconds): {call.duration_seconds or 0}",
        f"Outcome: {_or_none(call.call_outcome)}",
        f"Intent: {_or_none(call.intent)}",
        f"Caller: {_name(contact.first_name, contact.last_name) if contact else 'unknown'}",
        "Transcript:",
        _clip_tail(call.transcript.strip(), MAX_TRANSCRIPT_CHARACTERS),
    ]
    known = [
        (PHONE, call.from_number),
        (PHONE, call.to_number),
        *_contact_known(contact),
    ]
    return Subject(text="\n".join(lines), known=tuple(known))


async def conversation_subject(db: AsyncSession, tenant_id: UUID, conversation_id: UUID) -> tuple[str, Subject]:
    """The channel to reply on, and the thread so far. Internal notes are never included."""
    result = await db.execute(
        select(Conversation, Contact)
        .join(Contact, Contact.id == Conversation.contact_id)
        .where(Conversation.id == conversation_id, Conversation.tenant_id == tenant_id)
    )
    row = result.one_or_none()
    if row is None:
        raise CopilotNotFound("Conversation not found")
    conversation, contact = row
    rows = (
        await db.execute(
            select(Message)
            .where(Message.conversation_id == conversation.id, Message.direction != "note")
            .order_by(Message.created_at.desc(), Message.id)
            .limit(MAX_THREAD_MESSAGES)
        )
    ).scalars().all()
    if not rows:
        raise CopilotNothingToSend("This conversation has no messages to reply to.")
    thread = [
        f"[{message.direction}] {_when(message.created_at)}: {_clip_head(message.body, MAX_MESSAGE_CHARACTERS)}"
        for message in reversed(rows)
    ]
    lines = [
        "Record type: conversation",
        f"Channel: {conversation.channel}",
        f"Contact: {_name(contact.first_name, contact.last_name)}",
        f"Email: {_or_none(contact.email)}",
        f"Phone: {_or_none(contact.phone)}",
    ]
    known = _contact_known(contact)
    return conversation.channel, Subject(
        text="\n".join([*lines, "Thread:", _clip_tail("\n".join(thread), MAX_CONTEXT_CHARACTERS)]),
        known=tuple(known),
    )
