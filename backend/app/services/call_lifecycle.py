"""Call lifecycle: provider status, recordings, outbound calls, live transfers, summaries and retention.

Provider webhooks and API requests both go through here, so the rules for status order, consent,
business hours and capacity are written once.
"""

import asyncio
import logging
from datetime import datetime, timedelta
from uuid import UUID, uuid4

from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import (
    BackgroundJob,
    Call,
    CallStatusEnum,
    Contact,
    ConsentChannelEnum,
    ConsentStatusEnum,
    PhoneNumber,
    Tenant,
)
from app.schemas.receptionist import ReceptionistSettings
from app.services.business_hours import is_open
from app.services.clock import utc_now
from app.services.consent import current_consent
from app.services.jobs import enqueue_job, register_job
from app.services.phone import normalize_e164
from app.services.twilio_service import TwilioService
from app.services.workspace_clients import build_twilio_service, optional_ai_service
from app.services.ai_service import AIService

logger = logging.getLogger(__name__)

ACTIVE_STATUSES = (
    CallStatusEnum.INCOMING,
    CallStatusEnum.RINGING,
    CallStatusEnum.CONNECTED,
    CallStatusEnum.ON_HOLD,
)
# A call still "active" after this long is stale (a missed webhook), so it stops counting against capacity.
STALE_ACTIVE_AFTER = timedelta(hours=4)
PROVIDER_STATUS = {
    "queued": CallStatusEnum.INCOMING,
    "initiated": CallStatusEnum.INCOMING,
    "ringing": CallStatusEnum.RINGING,
    "in-progress": CallStatusEnum.CONNECTED,
    "completed": CallStatusEnum.COMPLETED,
    "busy": CallStatusEnum.MISSED,
    "no-answer": CallStatusEnum.MISSED,
    "canceled": CallStatusEnum.MISSED,
    "failed": CallStatusEnum.FAILED,
}
# A status can only move forward. A late "ringing" webhook never reopens a completed call.
STATUS_RANK = {
    CallStatusEnum.INCOMING: 0,
    CallStatusEnum.RINGING: 1,
    CallStatusEnum.CONNECTED: 2,
    CallStatusEnum.ON_HOLD: 2,
    CallStatusEnum.TRANSFERRED: 3,
    CallStatusEnum.COMPLETED: 4,
    CallStatusEnum.MISSED: 4,
    CallStatusEnum.FAILED: 4,
}
TERMINAL_STATUSES = frozenset({CallStatusEnum.COMPLETED, CallStatusEnum.MISSED, CallStatusEnum.FAILED})
LIVE_STATUSES = (CallStatusEnum.CONNECTED, CallStatusEnum.ON_HOLD)

SUMMARY_JOB = "call.summarize"
PURGE_JOB = "calls.purge_artifacts"
SUMMARY_IDEMPOTENCY = "call-summary:{call_id}"


class PublicUrlNotConfiguredError(RuntimeError):
    """PUBLIC_BASE_URL is needed so Twilio can reach the webhooks and the signatures can be checked."""


class OutboundRefusedError(Exception):
    """An outbound call is not allowed. The message is safe to show to the user."""


class ProviderRejectedCallError(Exception):
    """The telephony provider refused to place the call. No call is reported as placed."""


class CallNotLiveError(Exception):
    """A transfer needs a call that is connected."""


class AmbiguousCallError(LookupError):
    """More than one call record matches a provider call SID. This should not happen and is not guessed at."""


def public_url(path_and_query: str) -> str:
    base = settings.PUBLIC_BASE_URL
    if not base:
        raise PublicUrlNotConfiguredError(
            "PUBLIC_BASE_URL is not configured. Twilio needs a public address for call webhooks."
        )
    return f"{base}{path_and_query}"


def receptionist_settings(tenant: Tenant) -> ReceptionistSettings:
    return ReceptionistSettings.from_tenant_settings(tenant.settings)


async def find_call_by_sid(db: AsyncSession, call_sid: str) -> Call | None:
    result = await db.execute(select(Call).where(Call.call_sid == call_sid))
    rows = list(result.scalars().all())
    if len(rows) > 1:
        raise AmbiguousCallError(f"More than one call record has SID {call_sid}")
    return rows[0] if rows else None


async def count_active_calls(db: AsyncSession, tenant_id: UUID, now: datetime) -> int:
    result = await db.execute(
        select(func.count(Call.id)).where(
            Call.tenant_id == tenant_id,
            Call.status.in_(ACTIVE_STATUSES),
            or_(Call.started_at.is_(None), Call.started_at >= now - STALE_ACTIVE_AFTER),
        )
    )
    return int(result.scalar() or 0)


def map_provider_status(provider_status: str | None) -> str | None:
    if not provider_status:
        return None
    return PROVIDER_STATUS.get(provider_status.strip().lower())


def advance_status(current: str, incoming: str) -> str:
    """The status that results from a provider update. Lower-ranked updates are ignored."""
    if STATUS_RANK.get(incoming, 0) >= STATUS_RANK.get(current, 0):
        return incoming
    return current


async def apply_provider_status(
    db: AsyncSession,
    call: Call,
    provider_status: str | None,
    duration_seconds: int | None,
    now: datetime,
) -> bool:
    """Apply one provider status webhook. Repeating a webhook changes nothing. Returns True if the call changed."""
    mapped = map_provider_status(provider_status)
    if mapped is None:
        return False
    new_status = advance_status(call.status, mapped)
    new_duration = duration_seconds if duration_seconds is not None else call.duration_seconds
    if new_status == call.status and new_duration == call.duration_seconds:
        return False
    call.status = new_status
    call.duration_seconds = new_duration
    if new_status in TERMINAL_STATUSES and call.ended_at is None:
        call.ended_at = now
    await db.commit()
    if new_status == CallStatusEnum.COMPLETED:
        await enqueue_job(
            db,
            tenant_id=call.tenant_id,
            kind=SUMMARY_JOB,
            payload={"call_id": str(call.id)},
            idempotency_key=SUMMARY_IDEMPOTENCY.format(call_id=call.id),
        )
    if new_status == CallStatusEnum.COMPLETED:
        # Imported here: automations depends on this module's neighbours, so a module-level import would cycle.
        from app.services.automations import run_trigger_safely

        await run_trigger_safely(db, tenant_id=call.tenant_id, trigger="call_ended", entity_id=call.id)
    return True


async def apply_recording(
    db: AsyncSession,
    call: Call,
    *,
    recording_sid: str,
    recording_url: str,
    duration_seconds: int | None,
) -> None:
    """Store a finished recording. The audio is fetched through the API, never from a public URL."""
    call.recording_url = f"{recording_url}.mp3"
    call.recording_duration = duration_seconds
    call.call_metadata = {
        **(call.call_metadata or {}),
        "recording_sid": recording_sid,
        "recording_status": "completed",
    }
    await db.commit()


async def start_outbound_call(
    db: AsyncSession,
    *,
    tenant: Tenant,
    phone_number: PhoneNumber,
    contact: Contact,
    purpose: str,
    now: datetime,
) -> Call:
    """Place an outbound call after checking consent, business hours, capacity and the Twilio connection."""
    to_number = normalize_e164(contact.phone)
    if to_number is None:
        raise OutboundRefusedError("This contact has no valid phone number.")
    if await current_consent(db, tenant.id, contact.id, ConsentChannelEnum.VOICE) != ConsentStatusEnum.GRANTED:
        raise OutboundRefusedError("Voice consent is not granted for this contact.")
    recv = receptionist_settings(tenant)
    if not is_open(recv.business_hours, now):
        raise OutboundRefusedError("Outbound calls can only be placed during business hours.")
    if await count_active_calls(db, tenant.id, now) >= recv.max_concurrent_calls:
        raise OutboundRefusedError("The concurrent call limit has been reached. Try again shortly.")

    call_id = uuid4()
    # Build both URLs before the call row exists, so a missing PUBLIC_BASE_URL leaves no orphan record.
    voice_url = public_url(f"/api/v1/telephony/twilio/voice?call_id={call_id}")
    status_url = public_url("/api/v1/telephony/twilio/status")
    twilio = await build_twilio_service(db, tenant.id)

    call = Call(
        id=call_id,
        tenant_id=tenant.id,
        phone_number_id=phone_number.id,
        contact_id=contact.id,
        ai_agent_id=phone_number.ai_agent_id,
        direction="outbound",
        from_number=phone_number.number,
        to_number=to_number,
        status=CallStatusEnum.RINGING,
        started_at=now,
        call_metadata={"purpose": purpose, "turns": 0, "recording_status": "not_requested"},
    )
    db.add(call)
    await db.commit()

    try:
        call_sid = twilio.create_call(
            from_number=phone_number.number,
            to_number=to_number,
            twiml_url=voice_url,
            status_callback=status_url,
        )
    except Exception as exc:  # noqa: BLE001 - the provider's refusal is reported, never hidden
        call.status = CallStatusEnum.FAILED
        call.ended_at = now
        call.call_metadata = {**call.call_metadata, "provider_error": type(exc).__name__}
        await db.commit()
        raise ProviderRejectedCallError("The telephony provider rejected the call.") from exc

    call.call_sid = call_sid
    await db.commit()
    await db.refresh(call)
    return call


async def transfer_live_call(db: AsyncSession, call: Call, to_number: str) -> None:
    """Move a connected call to another number through Twilio. Marks the call transferred only after Twilio accepts it."""
    if call.status not in LIVE_STATUSES or not call.call_sid:
        raise CallNotLiveError("Only a connected call can be transferred.")
    twilio: TwilioService = await build_twilio_service(db, call.tenant_id)
    twilio.transfer_call(call.call_sid, to_number)
    call.status = CallStatusEnum.TRANSFERRED
    call.call_outcome = call.call_outcome or "transferred"
    await db.commit()


class RecordingStateError(Exception):
    """The call's recording is not in a state that allows the requested action. The message is safe to show."""


async def set_call_recording(db: AsyncSession, call: Call, action: str) -> str:
    """Start or stop recording a connected call through Twilio. The recording state is kept on the call."""
    if call.status not in LIVE_STATUSES or not call.call_sid:
        raise CallNotLiveError("Only a connected call can be recorded.")
    meta = dict(call.call_metadata or {})
    twilio: TwilioService = await build_twilio_service(db, call.tenant_id)
    if action == "start":
        if meta.get("recording_status") == "in_progress":
            raise RecordingStateError("This call is already being recorded.")
        recording_sid = twilio.start_recording(call.call_sid, public_url("/api/v1/telephony/twilio/recording"))
        meta.pop("recording_error", None)
        meta.update({"recording_sid": recording_sid, "recording_status": "in_progress"})
    elif action == "stop":
        recording_sid = meta.get("recording_sid")
        if meta.get("recording_status") != "in_progress" or not recording_sid:
            raise RecordingStateError("No recording is in progress for this call.")
        twilio.stop_recording(call.call_sid, recording_sid)
        meta["recording_status"] = "stopped"
    else:
        raise ValueError(f"Unknown recording action: {action}")
    call.call_metadata = meta
    await db.commit()
    return meta["recording_status"]


async def summarize_call_job(db: AsyncSession, job: BackgroundJob) -> None:
    """Write the call summary. Uses the workspace's AI when connected; otherwise a rule-based summary of facts."""
    call = await db.get(Call, UUID(job.payload["call_id"]))
    if call is None or call.tenant_id != job.tenant_id:
        return
    meta = dict(call.call_metadata or {})
    ai: AIService | None = await optional_ai_service(db, job.tenant_id)
    if ai is not None and call.transcript:
        summary = await asyncio.to_thread(ai.generate_call_summary, call.transcript)
        if not summary:
            # The AI service reports failures as an empty string. Raising makes the job retry.
            raise RuntimeError("The AI summary was unavailable")
        sentiment = await asyncio.to_thread(ai.detect_sentiment, call.transcript)
        call.summary = summary
        call.sentiment = sentiment.get("sentiment", call.sentiment)
        meta["summary_source"] = "ai"
    else:
        call.summary = rule_based_summary(call, meta)
        meta["summary_source"] = "rule_based"
    call.call_metadata = meta
    await db.commit()


def rule_based_summary(call: Call, meta: dict) -> str:
    """A factual summary that needs no model. It only states what the call record holds."""
    turns = int(meta.get("turns", 0))
    if not call.transcript:
        return f"No speech was captured. Duration {call.duration_seconds or 0} seconds."
    outcome = call.call_outcome or "no outcome recorded"
    return (
        f"{call.direction.capitalize() if call.direction else 'Call'} call lasting "
        f"{call.duration_seconds or 0} seconds with {turns} caller turn(s). Outcome: {outcome}."
    )


async def purge_artifacts_job(db: AsyncSession, job: BackgroundJob) -> None:
    """Delete recordings and transcripts older than the workspace's retention period.

    The provider's recording is deleted first. If that fails the local copy is kept and the job retries,
    so nothing is marked purged while it still exists at the provider.
    """
    tenant = await db.get(Tenant, job.tenant_id)
    if tenant is None:
        return
    retention = receptionist_settings(tenant).recording_retention_days
    cutoff = utc_now() - timedelta(days=retention)
    result = await db.execute(
        select(Call).where(
            Call.tenant_id == job.tenant_id,
            Call.created_at < cutoff,
            or_(Call.transcript.isnot(None), Call.summary.isnot(None), Call.recording_url.isnot(None)),
        )
    )
    calls = list(result.scalars().all())
    if not calls:
        return
    twilio: TwilioService | None = None
    for call in calls:
        recording_sid = (call.call_metadata or {}).get("recording_sid")
        if call.recording_url and recording_sid:
            if twilio is None:
                twilio = await build_twilio_service(db, job.tenant_id)
            twilio.delete_recording(recording_sid)
        meta = dict(call.call_metadata or {})
        meta.pop("recording_sid", None)
        meta["artifacts_purged_at"] = utc_now().isoformat()
        call.transcript = None
        call.summary = None
        call.intent = None
        call.entities = {}
        call.recording_url = None
        call.recording_duration = None
        call.call_metadata = meta
    await db.commit()


async def enqueue_daily_retention(db: AsyncSession, now: datetime) -> int:
    """Queue one retention run per active workspace per day. Repeated calls the same day queue nothing new."""
    result = await db.execute(select(Tenant.id).where(Tenant.is_active.is_(True)))
    tenant_ids = list(result.scalars().all())
    for tenant_id in tenant_ids:
        await enqueue_job(
            db,
            tenant_id=tenant_id,
            kind=PURGE_JOB,
            payload={},
            idempotency_key=f"retention:{tenant_id}:{now.date().isoformat()}",
        )
    return len(tenant_ids)


register_job(SUMMARY_JOB, summarize_call_job)
register_job(PURGE_JOB, purge_artifacts_job)
