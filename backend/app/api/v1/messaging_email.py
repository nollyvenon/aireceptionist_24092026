"""Inbound email webhook. The email provider posts each received reply here, signed with a shared secret.

The body is JSON with the keys from, to, subject, text and message_id. The signature is checked over
the raw body before anything is parsed or stored. Without a configured secret and inbound domain,
the endpoint refuses every request rather than accepting unsigned mail.
"""

import json
import logging

from fastapi import APIRouter, Depends, HTTPException, Request, status
from fastapi.responses import PlainTextResponse
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import Tenant
from app.security.feature_gate import require_messaging_module
from app.services.clock import utc_now
from app.services.inbound_email import record_inbound_email, verify_signature, workspace_slug_for

logger = logging.getLogger(__name__)

router = APIRouter(
    prefix="/messaging/email",
    tags=["Messaging webhooks"],
    dependencies=[Depends(require_messaging_module)],
)

SIGNATURE_HEADER = "X-Signature"


def _text_field(payload: dict, key: str) -> str:
    value = payload.get(key, "")
    if value is None:
        return ""
    if not isinstance(value, str):
        raise HTTPException(status_code=400, detail=f"{key} must be text")
    return value


@router.post("/inbound")
async def inbound_email(request: Request, db: AsyncSession = Depends(get_db)):
    if not settings.EMAIL_INBOUND_SECRET or not settings.EMAIL_INBOUND_DOMAIN:
        raise HTTPException(status_code=503, detail="Inbound email is not configured on this server.")
    raw = await request.body()
    if not verify_signature(settings.EMAIL_INBOUND_SECRET, raw, request.headers.get(SIGNATURE_HEADER, "")):
        logger.warning("Rejected an inbound email with an invalid signature")
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Invalid signature")
    try:
        payload = json.loads(raw)
    except ValueError as exc:
        raise HTTPException(status_code=400, detail="The body must be a JSON object") from exc
    if not isinstance(payload, dict):
        raise HTTPException(status_code=400, detail="The body must be a JSON object")

    slug = workspace_slug_for(_text_field(payload, "to"), settings.EMAIL_INBOUND_DOMAIN)
    tenant = None
    if slug is not None:
        tenant = (await db.execute(select(Tenant).where(Tenant.slug == slug))).scalar_one_or_none()
    if tenant is None or not tenant.is_active:
        raise HTTPException(status_code=404, detail="Unknown recipient")

    try:
        await record_inbound_email(
            db,
            tenant_id=tenant.id,
            sender=_text_field(payload, "from"),
            subject=_text_field(payload, "subject"),
            body=_text_field(payload, "text"),
            provider_message_id=_text_field(payload, "message_id"),
            moment=utc_now(),
        )
    except ValueError as exc:
        raise HTTPException(status_code=400, detail=str(exc)) from exc
    await db.commit()
    return PlainTextResponse("", status_code=status.HTTP_204_NO_CONTENT)
