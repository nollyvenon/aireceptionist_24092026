"""The AI receptionist's conversation: greeting, one turn per caller utterance, and every record it creates."""

import asyncio
import logging
from dataclasses import dataclass
from datetime import datetime
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.exc import IntegrityError
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    AIAgent,
    Appointment,
    AppointmentStatusEnum,
    Call,
    CallStatusEnum,
    Contact,
    KnowledgeBaseDoc,
    PhoneNumber,
    Tenant,
)
from app.schemas.receptionist import ReceptionistSettings
from app.services.ai_service import AIService
from app.services.business_hours import is_open
from app.services.call_lifecycle import (
    count_active_calls,
    public_url,
    receptionist_settings,
)
from app.services.integrations.catalog import EVENT_APPOINTMENT_REQUESTED
from app.services.integrations.hooks import record_appointment_change
from app.services.phone import lookup_variants, normalize_e164
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.voice_receptionist import (
    APPOINTMENT_TEXT,
    GOODBYE_TEXT,
    HANDOFF_UNAVAILABLE_TEXT,
    LEAD_TEXT,
    NO_ANSWER_TEXT,
    SILENCE_TEXT,
    TURN_LIMIT_TEXT,
    answer_from_documents,
    classify_turn,
    gather_speech,
    say_and_dial,
    say_and_hangup,
)
from app.services.workspace_clients import build_twilio_service, optional_ai_service

logger = logging.getLogger(__name__)

DEFAULT_AGENT_PROMPT = (
    "You are the AI receptionist for this business. Be polite, brief and accurate."
)
GROUNDED_RULES = (
    "Answer the caller using only the documents below. If the documents do not answer the "
    "question, say you will pass it to the team. Reply in at most three short sentences."
)
MAX_CONTEXT_DOCUMENTS = 3
MAX_CONTEXT_CHARACTERS = 2000
MAX_SPOKEN_CHARACTERS = 600
MAX_KB_DOCUMENTS = 200
UNKNOWN_CALLER_NAME = "Unknown caller"


@dataclass(frozen=True)
class SpokenReply:
    twiml: str
    spoken: str


def speech_action_url(call_id: UUID) -> str:
    return public_url(f"/api/v1/telephony/twilio/speech?call_id={call_id}")


def recording_callback_url() -> str:
    return public_url("/api/v1/telephony/twilio/recording")


async def resolve_inbound_number(db: AsyncSession, to_raw: str) -> PhoneNumber | None:
    """The active number the caller dialled. Unknown or ambiguous numbers resolve to nothing."""
    e164 = normalize_e164(to_raw)
    if e164 is None:
        return None
    result = await db.execute(
        select(PhoneNumber).where(
            PhoneNumber.number.in_(lookup_variants(e164)),
            PhoneNumber.is_active.is_(True),
        )
    )
    rows = list(result.scalars().all())
    return rows[0] if len(rows) == 1 else None


async def find_contact_by_phone(db: AsyncSession, tenant_id: UUID, e164: str | None) -> Contact | None:
    """The one active contact with this phone number. Several matches are not guessed at."""
    if e164 is None:
        return None
    result = await db.execute(
        select(Contact).where(
            Contact.tenant_id == tenant_id,
            Contact.phone.in_(lookup_variants(e164)),
            Contact.is_active.is_(True),
        )
    )
    rows = list(result.scalars().all())
    return rows[0] if len(rows) == 1 else None


async def load_agent(db: AsyncSession, tenant_id: UUID, number: PhoneNumber) -> AIAgent | None:
    if number.ai_agent_id is None:
        return None
    result = await db.execute(
        select(AIAgent).where(AIAgent.id == number.ai_agent_id, AIAgent.tenant_id == tenant_id)
    )
    return result.scalar_one_or_none()


async def ensure_contact(
    db: AsyncSession, tenant_id: UUID, e164: str | None, name: str | None
) -> Contact:
    """The contact for this caller. Creates a lead when the number is new, and never overwrites a confirmed name."""
    contact = await find_contact_by_phone(db, tenant_id, e164)
    if contact is not None:
        if name and contact.first_name == UNKNOWN_CALLER_NAME:
            contact.first_name = name
            await db.commit()
        return contact
    contact = Contact(
        tenant_id=tenant_id,
        first_name=name or UNKNOWN_CALLER_NAME,
        phone=e164,
        lead_status="new",
        source="phone",
        custom_fields={"name_confirmed": bool(name)},
    )
    db.add(contact)
    await db.commit()
    await db.refresh(contact)
    return contact


async def _existing_call(db: AsyncSession, tenant_id: UUID, call_sid: str) -> Call | None:
    result = await db.execute(
        select(Call).where(Call.tenant_id == tenant_id, Call.call_sid == call_sid)
    )
    return result.scalar_one_or_none()


async def start_inbound_call(
    db: AsyncSession,
    *,
    tenant: Tenant,
    number: PhoneNumber,
    call_sid: str,
    from_raw: str,
    to_raw: str,
    now: datetime,
) -> SpokenReply:
    """Answer an inbound call: check hours and capacity, identify the caller, create the call record and greet."""
    recv = receptionist_settings(tenant)
    existing = await _existing_call(db, tenant.id, call_sid)
    if existing is not None:
        # Twilio retries a webhook it did not get a response to. Resume the same call instead of starting over.
        return SpokenReply(
            twiml=gather_speech(speech_action_url(existing.id), "Please go ahead."),
            spoken="Please go ahead.",
        )

    if not is_open(recv.business_hours, now):
        await _record_refused_call(db, tenant, number, call_sid, from_raw, to_raw, now, "after_hours")
        return SpokenReply(twiml=say_and_hangup(recv.closed_message), spoken=recv.closed_message)

    if await count_active_calls(db, tenant.id, now) >= recv.max_concurrent_calls:
        await _record_refused_call(db, tenant, number, call_sid, from_raw, to_raw, now, "capacity_reached")
        return SpokenReply(twiml=say_and_hangup(recv.busy_message), spoken=recv.busy_message)

    agent = await load_agent(db, tenant.id, number)
    contact = await find_contact_by_phone(db, tenant.id, normalize_e164(from_raw))
    call = Call(
        id=uuid4(),
        tenant_id=tenant.id,
        phone_number_id=number.id,
        contact_id=contact.id if contact else None,
        ai_agent_id=agent.id if agent else None,
        call_sid=call_sid,
        direction="inbound",
        from_number=from_raw,
        to_number=to_raw,
        status=CallStatusEnum.CONNECTED,
        started_at=now,
        call_metadata={"turns": 0, "recording_status": "not_requested"},
    )
    db.add(call)
    try:
        await db.commit()
    except IntegrityError:
        # A concurrent retry created the same call first. Resume that one.
        await db.rollback()
        existing = await _existing_call(db, tenant.id, call_sid)
        if existing is None:
            raise
        return SpokenReply(
            twiml=gather_speech(speech_action_url(existing.id), "Please go ahead."),
            spoken="Please go ahead.",
        )
    await db.refresh(call)

    if number.recording_enabled:
        await start_call_recording(db, call)

    greeting = agent.greeting if agent and agent.greeting else f"Thank you for calling {tenant.name}."
    spoken = f"{recv.disclosure_message} {greeting}"
    return SpokenReply(twiml=gather_speech(speech_action_url(call.id), spoken), spoken=spoken)


async def _record_refused_call(
    db: AsyncSession,
    tenant: Tenant,
    number: PhoneNumber,
    call_sid: str,
    from_raw: str,
    to_raw: str,
    now: datetime,
    outcome: str,
) -> None:
    """Keep a record of calls the receptionist turned away, so staff can see them."""
    call = Call(
        id=uuid4(),
        tenant_id=tenant.id,
        phone_number_id=number.id,
        call_sid=call_sid,
        direction="inbound",
        from_number=from_raw,
        to_number=to_raw,
        status=CallStatusEnum.MISSED,
        started_at=now,
        ended_at=now,
        call_outcome=outcome,
        call_metadata={"turns": 0, "recording_status": "not_requested"},
    )
    db.add(call)
    await db.commit()


async def start_call_recording(db: AsyncSession, call: Call) -> None:
    """Start the recording. A failure is recorded on the call and the conversation carries on."""
    try:
        twilio = await build_twilio_service(db, call.tenant_id)
        recording_sid = twilio.start_recording(call.call_sid, recording_callback_url())
    except ProviderNotConfiguredError as exc:
        call.call_metadata = {**call.call_metadata, "recording_status": "unavailable", "recording_error": str(exc)}
    except Exception as exc:  # noqa: BLE001 - recording is best effort, the conversation must go on
        logger.warning("Could not start recording for call %s: %s", call.id, type(exc).__name__)
        call.call_metadata = {**call.call_metadata, "recording_status": "failed", "recording_error": type(exc).__name__}
    else:
        call.call_metadata = {**call.call_metadata, "recording_sid": recording_sid, "recording_status": "in_progress"}
    await db.commit()


async def _knowledge_documents(db: AsyncSession, tenant_id: UUID, agent: AIAgent | None) -> list[KnowledgeBaseDoc]:
    query = select(KnowledgeBaseDoc).where(KnowledgeBaseDoc.tenant_id == tenant_id)
    if agent is not None:
        query = query.where(
            (KnowledgeBaseDoc.ai_agent_id.is_(None)) | (KnowledgeBaseDoc.ai_agent_id == agent.id)
        )
    result = await db.execute(query.limit(MAX_KB_DOCUMENTS))
    return list(result.scalars().all())


def _grounded_context(question: str, documents: list[KnowledgeBaseDoc]) -> str:
    """The workspace documents most related to the question, trimmed for the prompt."""
    ranked = sorted(
        documents,
        key=lambda doc: -len(
            {w for w in question.lower().split() if len(w) >= 3} & set((doc.title + " " + (doc.content or "")).lower().split())
        ),
    )[:MAX_CONTEXT_DOCUMENTS]
    return "\n---\n".join(
        f"{doc.title}\n{(doc.content or '')[:MAX_CONTEXT_CHARACTERS]}" for doc in ranked
    )


async def _answer_question(
    db: AsyncSession, tenant_id: UUID, agent: AIAgent | None, question: str
) -> tuple[str, str]:
    """Answer a question. Returns (spoken text, answer source). The source is "ai", "documents" or "none"."""
    documents = await _knowledge_documents(db, tenant_id, agent)
    pairs = [(doc.title, doc.content or "") for doc in documents]
    ai: AIService | None = await optional_ai_service(db, tenant_id)
    if ai is not None and documents:
        system_prompt = (agent.system_prompt if agent and agent.system_prompt else DEFAULT_AGENT_PROMPT)
        system_prompt = f"{system_prompt}\n\n{GROUNDED_RULES}\n\nDocuments:\n{_grounded_context(question, documents)}"
        try:
            reply = await asyncio.to_thread(
                ai.generate_response,
                [{"role": "user", "content": question}],
                system_prompt,
                0.3,
                300,
            )
            if reply and reply.strip():
                return reply.strip()[:MAX_SPOKEN_CHARACTERS], "ai"
        except Exception as exc:  # noqa: BLE001 - fall back to the documents, and record that it happened
            logger.warning("AI answer failed, using document answer: %s", type(exc).__name__)
    answer = answer_from_documents(question, pairs)
    if answer is None:
        return NO_ANSWER_TEXT, "none"
    return answer.text[:MAX_SPOKEN_CHARACTERS], "documents"


async def handle_turn(
    db: AsyncSession,
    *,
    tenant: Tenant,
    call: Call,
    number: PhoneNumber,
    speech: str,
) -> SpokenReply:
    """Handle one caller utterance and return the TwiML that answers it. Every turn is written to the transcript."""
    recv: ReceptionistSettings = receptionist_settings(tenant)
    meta = dict(call.call_metadata or {})
    turns = int(meta.get("turns", 0)) + 1
    meta["turns"] = turns
    agent = await load_agent(db, tenant.id, number)
    # Whether the agent may hand off at all. Without a forwarding number the handoff becomes a callback request.
    allow_handoff = agent.can_transfer_calls if agent else True
    can_book = agent.can_book_appointments if agent else True
    can_qualify = agent.can_qualify_leads if agent else True

    if turns > recv.max_turns:
        return await _finish(db, call, meta, speech, TURN_LIMIT_TEXT, "turn_limit_reached", hangup=True)

    decision = classify_turn(
        speech,
        escalation_keywords=list(agent.escalation_keywords or []) if agent else [],
        can_transfer=allow_handoff,
        can_book=can_book,
        can_qualify=can_qualify,
    )

    if decision.intent == "silence":
        call.call_metadata = meta
        await db.commit()
        return SpokenReply(
            twiml=gather_speech(speech_action_url(call.id), SILENCE_TEXT),
            spoken=SILENCE_TEXT,
        )

    if decision.intent == "goodbye":
        return await _finish(db, call, meta, speech, GOODBYE_TEXT, "caller_ended", hangup=True)

    if decision.intent == "handoff":
        if allow_handoff and number.forwarding_number:
            call.status = CallStatusEnum.TRANSFERRED
            return await _finish(
                db, call, meta, speech, "Connecting you to a team member now.", "transferred",
                hangup=False, dial=number.forwarding_number,
            )
        contact = await ensure_contact(db, tenant.id, normalize_e164(call.from_number), None)
        contact.lead_status = "callback_requested"
        contact.next_follow_up = None
        call.contact_id = contact.id
        await db.commit()
        return await _finish(db, call, meta, speech, HANDOFF_UNAVAILABLE_TEXT, "callback_requested", hangup=True)

    if decision.intent == "appointment":
        contact = await ensure_contact(db, tenant.id, normalize_e164(call.from_number), None)
        call.contact_id = contact.id
        appointment = Appointment(
            tenant_id=tenant.id,
            contact_id=contact.id,
            title="Appointment request from phone call",
            description=speech[:1000],
            status=AppointmentStatusEnum.REQUESTED,
            apt_metadata={"source": "ai_receptionist", "call_id": str(call.id)},
        )
        db.add(appointment)
        await record_appointment_change(
            db, tenant_id=tenant.id, appointment=appointment, event_type=EVENT_APPOINTMENT_REQUESTED
        )
        return await _finish(db, call, meta, speech, APPOINTMENT_TEXT, "appointment_requested", hangup=False)

    if decision.intent == "lead":
        contact = await ensure_contact(db, tenant.id, normalize_e164(call.from_number), decision.caller_name)
        call.contact_id = contact.id
        if contact.lead_status in (None, "", "callback_requested"):
            contact.lead_status = "new"
        await db.commit()
        return await _finish(db, call, meta, speech, LEAD_TEXT, "lead_captured", hangup=False)

    answer, source = await _answer_question(db, tenant.id, agent, speech)
    meta["answer_source"] = source
    return await _finish(db, call, meta, speech, answer, "answered_question", hangup=False)


async def _finish(
    db: AsyncSession,
    call: Call,
    meta: dict,
    caller_said: str,
    reply: str,
    outcome: str,
    *,
    hangup: bool,
    dial: str | None = None,
) -> SpokenReply:
    """Write the turn to the transcript and the call record, then return the TwiML for the reply."""
    line = f"Caller: {caller_said}\nAssistant: {reply}\n"
    call.transcript = f"{call.transcript or ''}{line}"
    call.call_outcome = outcome
    call.call_metadata = meta
    await db.commit()
    if dial:
        return SpokenReply(twiml=say_and_dial(reply, dial), spoken=reply)
    if hangup:
        return SpokenReply(twiml=say_and_hangup(reply), spoken=reply)
    return SpokenReply(twiml=gather_speech(speech_action_url(call.id), reply), spoken=reply)


async def load_call_for_tenant(db: AsyncSession, call_id: UUID) -> Call | None:
    result = await db.execute(select(Call).where(Call.id == call_id))
    return result.scalar_one_or_none()
