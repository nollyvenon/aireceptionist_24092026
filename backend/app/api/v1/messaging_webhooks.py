"""Twilio messaging webhooks: inbound texts and delivery status.

Every request is checked against the workspace's own Twilio auth token before anything is stored.
Inbound texts are stored once per Twilio message SID, so a redelivered webhook changes nothing.
"""

import logging
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import PlainTextResponse, Response
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Message, MessageChannelEnum, Tenant
from app.security.feature_gate import require_messaging_module
from app.services.call_lifecycle import PublicUrlNotConfiguredError, public_url
from app.services.clock import utc_now
from app.services.messaging import apply_status_callback, record_inbound_sms
from app.services.provider_errors import ProviderNotConfiguredError
from app.services.push import notify_new_message
from app.services.receptionist_flow import resolve_inbound_number
from app.services.twilio_service import validate_webhook_signature
from app.services.workspace_clients import twilio_credentials

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/messaging/twilio",
    tags=["Messaging webhooks"],
    dependencies=[Depends(require_messaging_module)],
)

EMPTY_TWIML = '<?xml version="1.0" encoding="UTF-8"?><Response/>'
WHATSAPP_PREFIX = "whatsapp:"


async def _verified_form(request: Request, auth_token: str) -> dict[str, str]:
    form = await request.form()
    params = {key: str(value) for key, value in form.items()}
    try:
        url = public_url(request.url.path + (f"?{request.url.query}" if request.url.query else ""))
    except PublicUrlNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail=str(exc)) from exc
    signature = request.headers.get("X-Twilio-Signature", "")
    if not validate_webhook_signature(auth_token, url, params, signature):
        logger.warning("Rejected a Twilio messaging webhook with an invalid signature on %s", request.url.path)
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    return params


async def _tenant_token(db: AsyncSession, tenant_id: UUID) -> str:
    try:
        return (await twilio_credentials(db, tenant_id)).auth_token
    except ProviderNotConfiguredError as exc:
        raise HTTPException(status_code=503, detail="Messaging is not available for this workspace.") from exc


@router.post("/inbound")
async def inbound_message(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    to_raw = str(form.get("To", ""))
    message_sid = str(form.get("MessageSid", ""))
    if not message_sid:
        raise HTTPException(status_code=400, detail="MessageSid is required")
    number = await resolve_inbound_number(db, to_raw.removeprefix(WHATSAPP_PREFIX))
    if number is None:
        raise HTTPException(status_code=404, detail="Unknown number")
    tenant = await db.get(Tenant, number.tenant_id)
    if tenant is None or not tenant.is_active:
        raise HTTPException(status_code=404, detail="Unknown number")
    token = await _tenant_token(db, tenant.id)
    params = await _verified_form(request, token)
    # Twilio addresses WhatsApp messages with a whatsapp: prefix on both the sender and our number.
    channel = MessageChannelEnum.WHATSAPP if to_raw.startswith(WHATSAPP_PREFIX) else MessageChannelEnum.SMS
    tenant_id = tenant.id
    # A redelivered webhook stores nothing new, so it must not push the workspace a second time.
    already_recorded = (
        await db.execute(select(Message.id).where(Message.provider_message_id == message_sid))
    ).first() is not None
    try:
        message = await record_inbound_sms(
            db,
            tenant_id=tenant_id,
            raw_from=str(params.get("From", "")).removeprefix(WHATSAPP_PREFIX),
            body=str(params.get("Body", "")),
            provider_message_id=message_sid,
            moment=utc_now(),
            channel=channel,
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    conversation_id = message.conversation_id
    await db.commit()
    if not already_recorded:
        await notify_new_message(db, tenant_id=tenant_id, conversation_id=conversation_id)
    return Response(content=EMPTY_TWIML, media_type="application/xml")


@router.post("/status")
async def delivery_status(request: Request, db: AsyncSession = Depends(get_db)):
    form = await request.form()
    our_number = str(form.get("From", "")).removeprefix(WHATSAPP_PREFIX)
    message_sid = str(form.get("MessageSid", ""))
    twilio_status = str(form.get("MessageStatus", ""))
    if not message_sid or not twilio_status:
        raise HTTPException(status_code=400, detail="MessageSid and MessageStatus are required")
    number = await resolve_inbound_number(db, our_number)
    if number is None:
        raise HTTPException(status_code=404, detail="Unknown number")
    token = await _tenant_token(db, number.tenant_id)
    await _verified_form(request, token)
    await apply_status_callback(
        db,
        tenant_id=number.tenant_id,
        provider_message_id=message_sid,
        twilio_status=twilio_status,
    )
    await db.commit()
    return PlainTextResponse("", status_code=status.HTTP_204_NO_CONTENT)
