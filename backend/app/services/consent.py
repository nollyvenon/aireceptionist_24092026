"""Consent history for contacts. The newest record for a channel decides whether it may be used."""

from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import ConsentChannelEnum, ConsentStatusEnum, ContactConsent

CHANNELS = (
    ConsentChannelEnum.VOICE,
    ConsentChannelEnum.SMS,
    ConsentChannelEnum.EMAIL,
    ConsentChannelEnum.WHATSAPP,
)
STATUSES = (ConsentStatusEnum.GRANTED, ConsentStatusEnum.REVOKED)


async def current_consent(
    db: AsyncSession, tenant_id: UUID, contact_id: UUID, channel: str
) -> str | None:
    """The latest status for the channel, or None when no consent has ever been recorded."""
    result = await db.execute(
        select(ContactConsent.status)
        .where(
            ContactConsent.tenant_id == tenant_id,
            ContactConsent.contact_id == contact_id,
            ContactConsent.channel == channel,
        )
        .order_by(ContactConsent.recorded_at.desc(), ContactConsent.id.desc())
        .limit(1)
    )
    return result.scalar_one_or_none()


async def record_consent(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    contact_id: UUID,
    channel: str,
    status: str,
    source: str,
    evidence: str | None,
    recorded_by_user_id: UUID | None,
) -> ContactConsent:
    """Append a consent decision. History is never edited, so the audit trail stays complete."""
    row = ContactConsent(
        tenant_id=tenant_id,
        contact_id=contact_id,
        channel=channel,
        status=status,
        source=source,
        evidence=evidence,
        recorded_by_user_id=recorded_by_user_id,
    )
    db.add(row)
    # The caller commits, so the consent record and its audit entry are written in one transaction.
    await db.flush()
    await db.refresh(row)
    return row


async def consent_history(
    db: AsyncSession, tenant_id: UUID, contact_id: UUID
) -> list[ContactConsent]:
    result = await db.execute(
        select(ContactConsent)
        .where(ContactConsent.tenant_id == tenant_id, ContactConsent.contact_id == contact_id)
        .order_by(ContactConsent.recorded_at.desc(), ContactConsent.id.desc())
    )
    return list(result.scalars().all())
