"""Whether a contact may be messaged on a channel right now.

Four rules, checked in order, each with its own reason: the contact is active, it has an address
for the channel, it has granted consent for the channel (no record means no consent), and it has
not reached the frequency cap for the last 24 hours. A blocked send is never sent and never queued.
"""

from datetime import timedelta
from uuid import UUID

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import Contact, Conversation, ConsentChannelEnum, ConsentStatusEnum, Message, MessageDirectionEnum, MessageChannelEnum, MessageStatusEnum
from app.services.consent import current_consent
from app.services.phone import normalize_e164

FREQUENCY_WINDOW = timedelta(hours=24)
COUNTED_STATUSES = (
    MessageStatusEnum.QUEUED,
    MessageStatusEnum.SENT,
    MessageStatusEnum.DELIVERED,
    MessageStatusEnum.READ,
)
CONSENT_FOR_CHANNEL = {
    MessageChannelEnum.SMS: ConsentChannelEnum.SMS,
    MessageChannelEnum.EMAIL: ConsentChannelEnum.EMAIL,
    MessageChannelEnum.WHATSAPP: ConsentChannelEnum.WHATSAPP,
}


def recipient_address(contact: Contact, channel: str) -> str | None:
    """The address a channel sends to, or None when the contact has none usable for that channel."""
    if channel == MessageChannelEnum.EMAIL:
        return contact.email.strip() if contact.email and contact.email.strip() else None
    if channel in (MessageChannelEnum.SMS, MessageChannelEnum.WHATSAPP):
        return normalize_e164(contact.phone)
    return None


async def recent_outbound_count(db: AsyncSession, tenant_id: UUID, contact_id: UUID, since) -> int:
    result = await db.execute(
        select(func.count(Message.id))
        .join(Conversation, Conversation.id == Message.conversation_id)
        .where(
            Message.tenant_id == tenant_id,
            Conversation.contact_id == contact_id,
            Message.direction == MessageDirectionEnum.OUTBOUND,
            Message.status.in_(COUNTED_STATUSES),
            Message.created_at >= since,
        )
    )
    return int(result.scalar() or 0)


async def send_block_reason(
    db: AsyncSession, *, tenant_id: UUID, contact: Contact, channel: str, moment
) -> str | None:
    """None when the send may go ahead, otherwise the reason it may not."""
    if not contact.is_active:
        return "The contact is archived"
    if channel not in CONSENT_FOR_CHANNEL:
        return "Unknown channel"
    if recipient_address(contact, channel) is None:
        return "The contact has no address for this channel"
    consent = await current_consent(db, tenant_id, contact.id, CONSENT_FOR_CHANNEL[channel])
    if consent is None:
        return f"No consent is recorded to contact the person by {channel}"
    if consent != ConsentStatusEnum.GRANTED:
        return f"The contact has opted out of {channel}"
    sent = await recent_outbound_count(db, tenant_id, contact.id, moment - FREQUENCY_WINDOW)
    if sent >= settings.MESSAGE_FREQUENCY_CAP_PER_DAY:
        return "The daily message limit for this contact has been reached"
    return None
