"""Twilio webhooks for the AI receptionist.

Every request is checked against the X-Twilio-Signature header with the auth token of the workspace
that owns the call. An unsigned or mis-signed request is refused before anything is read or written.
Responses are TwiML for the call webhooks and plain text for status and recording callbacks.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Call, PhoneNumber, Tenant
from app.services.call_lifecycle import (
    TERMINAL_STATUSES,
    AmbiguousCallError,
    PublicUrlNotConfiguredError,
    apply_provider_status,
    apply_recording,
    find_call_by_sid,
    public_url,
    receptionist_settings,
)
from app.services.billing.enforcement import PlanLimitExceeded, assert_call_capacity
from app.services.clock import utc_now
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.receptionist_flow import (
    handle_turn,
    resolve_inbound_number,
    speech_action_url,
    start_call_recording,
    start_inbound_call,
)
from app.services.twilio_service import validate_webhook_signature
from app.services.voice_receptionist import gather_speech, not_in_service, say_and_hangup
from app.services.workspace_clients import twilio_credentials

logger = logging.getLogger(__name__)

router = APIRouter(prefix="/telephony/twilio", tags=["Telephony"])

TWIML = "application/xml"


def _twiml(body: str) -> Response:
    return Response(content=body, media_type=TWIML)


def _unavailable() -> PlainTextResponse:
    return PlainTextResponse("Telephony is not available for this workspace.", status_code=503)


async def _verified_params(request: Request, auth_token: str) -> dict[str, str]:
    """Read the form and check its signature against the public URL Twilio called."""
    form = await request.form()
    params = {key: str(value) for key, value in form.items()}
    try:
        url = public_url(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
    except PublicUrlNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    signature = request.headers.get("X-Twilio-Signature", "")
    if not validate_webhook_signature(auth_token, url, params, signature):
        logger.warning("Rejected a Twilio webhook with an invalid signature on %s", request.url.path)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    return params


async def _tenant_token(db: AsyncSession, tenant_id: UUID) -> str:
    creds = await twilio_credentials(db, tenant_id)
    return creds.auth_token


async def _load_call(db: AsyncSession, call_id: UUID) -> Call:
    result = await db.execute(select(Call).where(Call.id == call_id))
    call = result.scalar_one_or_none()
    if call is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    return call


@router.post("/voice")
async def voice_webhook(
    request: Request,
    call_id: UUID | None = Query(None),
    db: AsyncSession = Depends(get_db),
):
    """An inbound call arrives here (no call_id). An outbound call, once answered, arrives with call_id."""
    if call_id is not None:
        return await _outbound_answer(request, call_id, db)
    form = await request.form()
    to_raw = str(form.get("To", ""))
    call_sid = str(form.get("CallSid", ""))
    if not call_sid:
        raise HTTPException(status_code=400, detail="CallSid is required")
    number = await resolve_inbound_number(db, to_raw)
    if number is None:
        return _twiml(not_in_service())
    tenant = await db.get(Tenant, number.tenant_id)
    if tenant is None or not tenant.is_active:
        return _twiml(not_in_service())
    try:
        token = await _tenant_token(db, tenant.id)
    except ProviderNotConfiguredError:
        return _unavailable()
    params = await _verified_params(request, token)
    now = utc_now()
    try:
        await assert_call_capacity(db, tenant.id, now)
    except PlanLimitExceeded:
        # The workspace's plan has no calls or minutes left this period. The caller hears the same message as
        # an inactive number, and no call record is written.
        logger.info("Refused an inbound call over the plan limit for workspace %s", tenant.id)
        return _twiml(not_in_service())
    result = await start_inbound_call(
        db,
        tenant=tenant,
        number=number,
        call_sid=call_sid,
        from_raw=str(params.get("From", "")),
        to_raw=to_raw,
        now=now,
    )
    return _twiml(result.twiml)


async def _outbound_answer(request: Request, call_id: UUID, db: AsyncSession) -> Response:
    call = await _load_call(db, call_id)
    if call.direction != "outbound":
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Call not found")
    tenant = await db.get(Tenant, call.tenant_id)
    try:
        token = await _tenant_token(db, call.tenant_id)
    except ProviderNotConfiguredError:
        return _unavailable()
    params = await _verified_params(request, token)
    sid = str(params.get("CallSid", ""))
    if call.call_sid and call.call_sid != sid:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    if call.call_sid is None:
        call.call_sid = sid
        await db.commit()
    number = await db.get(PhoneNumber, call.phone_number_id) if call.phone_number_id else None
    if number is None:
        return _twiml(say_and_hangup("Sorry, this call cannot continue."))
    if number.recording_enabled and (call.call_metadata or {}).get("recording_status") == "not_requested":
        await start_call_recording(db, call)
    recv = receptionist_settings(tenant)
    purpose = (call.call_metadata or {}).get("purpose", "")
    spoken = f"{recv.disclosure_message} Hello, this is {tenant.name} calling. {purpose}"
    return _twiml(gather_speech(speech_action_url(call.id), spoken))


@router.post("/speech")
async def speech_webhook(
    request: Request,
    call_id: UUID = Query(...),
    db: AsyncSession = Depends(get_db),
):
    """Each caller utterance arrives here as the transcript Twilio recognised."""
    call = await _load_call(db, call_id)
    tenant = await db.get(Tenant, call.tenant_id)
    try:
        token = await _tenant_token(db, call.tenant_id)
    except ProviderNotConfiguredError:
        return _unavailable()
    params = await _verified_params(request, token)
    if call.call_sid and call.call_sid != str(params.get("CallSid", "")):
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    if call.status in TERMINAL_STATUSES or tenant is None or not tenant.is_active:
        return _twiml(say_and_hangup("This call has ended."))
    number = await db.get(PhoneNumber, call.phone_number_id) if call.phone_number_id else None
    if number is None:
        return _twiml(say_and_hangup("Sorry, this call cannot continue."))
    result = await handle_turn(
        db,
        tenant=tenant,
        call=call,
        number=number,
        speech=str(params.get("SpeechResult", "")),
    )
    return _twiml(result.twiml)


@router.post("/status")
async def status_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """Call progress from Twilio. Repeating a status changes nothing, and status never moves backwards."""
    form = await request.form()
    call_sid = str(form.get("CallSid", ""))
    if not call_sid:
        raise HTTPException(status_code=400, detail="CallSid is required")
    try:
        call = await find_call_by_sid(db, call_sid)
    except AmbiguousCallError as exc:
        logger.error("Ambiguous call SID on status webhook: %s", call_sid)
        raise HTTPException(status_code=409, detail="Ambiguous call record") from exc
    if call is None:
        return PlainTextResponse("ok")
    try:
        token = await _tenant_token(db, call.tenant_id)
    except ProviderNotConfiguredError:
        return _unavailable()
    params = await _verified_params(request, token)
    raw_duration = str(params.get("CallDuration", ""))
    duration = int(raw_duration) if raw_duration.isdigit() else None
    await apply_provider_status(db, call, str(params.get("CallStatus", "")), duration, utc_now())
    return PlainTextResponse("ok")


@router.post("/recording")
async def recording_webhook(request: Request, db: AsyncSession = Depends(get_db)):
    """A recording has finished or failed. Audio is stored by reference and fetched through the API only."""
    form = await request.form()
    call_sid = str(form.get("CallSid", ""))
    if not call_sid:
        raise HTTPException(status_code=400, detail="CallSid is required")
    call = await find_call_by_sid(db, call_sid)
    if call is None:
        return PlainTextResponse("ok")
    try:
        token = await _tenant_token(db, call.tenant_id)
    except ProviderNotConfiguredError:
        return _unavailable()
    params = await _verified_params(request, token)
    recording_status = str(params.get("RecordingStatus", ""))
    if recording_status == "completed":
        raw_duration = str(params.get("RecordingDuration", ""))
        await apply_recording(
            db,
            call,
            recording_sid=str(params.get("RecordingSid", "")),
            recording_url=str(params.get("RecordingUrl", "")),
            duration_seconds=int(raw_duration) if raw_duration.isdigit() else None,
        )
    elif recording_status == "failed":
        call.call_metadata = {**(call.call_metadata or {}), "recording_status": "failed"}
        await db.commit()
    return PlainTextResponse("ok")
