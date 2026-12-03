"""Conversations: outbound sends, inbound messages, consent keywords and delivery status.

Every write happens inside the caller's transaction, so a send, its message row and its audit
entry are committed together. Provider calls run off the event loop. A message is stored before
the provider is called, so a failed call leaves a visible failed message rather than nothing.
"""

import asyncio
import logging
from uuid import UUID, uuid4

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Contact,
    ConsentStatusEnum,
    Conversation,
    ConversationStatusEnum,
    Message,
    MessageChannelEnum,
    MessageDirectionEnum,
    MessageStatusEnum,
)
from app.services.channels import ChannelError, build_channel
from app.services.consent import record_consent
from app.services.messaging_policy import CONSENT_FOR_CHANNEL, recipient_address, send_block_reason
from app.services.phone import lookup_variants, normalize_e164
from app.services.provider_errors import ProviderNotConfiguredError

logger = logging.getLogger(__name__)

MAX_ERROR_CHARACTERS = 500
STOP_KEYWORDS = frozenset({"STOP", "STOPALL", "UNSUBSCRIBE", "CANCEL", "END", "QUIT"})
START_KEYWORDS = frozenset({"START", "UNSTOP", "YES"})
# Provider states in the order they happen. A later state never moves a message back.
_RANK = {
    MessageStatusEnum.QUEUED: 0,
    MessageStatusEnum.SENT: 1,
    MessageStatusEnum.DELIVERED: 2,
    MessageStatusEnum.READ: 3,
}
_TWILIO_STATUS = {
    "queued": MessageStatusEnum.QUEUED,
    "accepted": MessageStatusEnum.QUEUED,
    "scheduled": MessageStatusEnum.QUEUED,
    "sending": MessageStatusEnum.SENT,
    "sent": MessageStatusEnum.SENT,
    "delivered": MessageStatusEnum.DELIVERED,
    "read": MessageStatusEnum.READ,
    "failed": MessageStatusEnum.FAILED,
    "undelivered": MessageStatusEnum.FAILED,
}


class MessageBlockedError(Exception):
    """The send policy refused the message. Nothing was sent or stored."""


async def get_or_create_conversation(
    db: AsyncSession, tenant_id: UUID, contact: Contact, channel: str
) -> Conversation:
    result = await db.execute(
        select(Conversation).where(
            Conversation.tenant_id == tenant_id,
            Conversation.contact_id == contact.id,
            Conversation.channel == channel,
        )
    )
    conversation = result.scalar_one_or_none()
    if conversation is None:
        conversation = Conversation(
            id=uuid4(),
            tenant_id=tenant_id,
            contact_id=contact.id,
            channel=channel,
            status=ConversationStatusEnum.OPEN,
            unread_count=0,
        )
        db.add(conversation)
        await db.flush()
    return conversation


async def _deliver(channel_impl, address: str, body: str, subject: str | None):
    """Run the provider call off the event loop. Its failures are returned as messages, not raised."""
    return await asyncio.to_thread(channel_impl.send, address, body, subject)


async def send_message(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    contact: Contact,
    channel: str,
    body: str,
    moment,
    subject: str | None = None,
    author_user_id: UUID | None = None,
    campaign_id: UUID | None = None,
) -> Message:
    """Send one message to a contact. Returns the stored message, whose status is sent or failed.

    Raises MessageBlockedError before anything is stored when the policy refuses the send.
    """
    reason = await send_block_reason(db, tenant_id=tenant_id, contact=contact, channel=channel, moment=moment)
    if reason is not None:
        raise MessageBlockedError(reason)
    address = recipient_address(contact, channel)
    conversation = await get_or_create_conversation(db, tenant_id, contact, channel)
    message = Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        campaign_id=campaign_id,
        author_user_id=author_user_id,
        direction=MessageDirectionEnum.OUTBOUND,
        channel=channel,
        status=MessageStatusEnum.QUEUED,
        body=body,
        subject=subject,
        created_at=moment,
    )
    db.add(message)
    await db.flush()
    try:
        channel_impl = await build_channel(db, tenant_id, channel)
        result = await _deliver(channel_impl, address, body, subject)
    except (ProviderNotConfiguredError, ChannelError) as exc:
        message.status = MessageStatusEnum.FAILED
        message.error = str(exc)[:MAX_ERROR_CHARACTERS]
        logger.warning("Message %s to contact %s failed: %s", message.id, contact.id, exc)
    else:
        message.status = MessageStatusEnum.SENT
        message.provider_message_id = result.provider_message_id
    conversation.last_message_at = moment
    return message


async def store_note(
    db: AsyncSession, *, tenant_id: UUID, conversation: Conversation, body: str, author_user_id: UUID, moment
) -> Message:
    """An internal note. It is stored in the thread and never sent to the contact."""
    note = Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        author_user_id=author_user_id,
        direction=MessageDirectionEnum.NOTE,
        channel=conversation.channel,
        status=MessageStatusEnum.NOTE,
        body=body,
        created_at=moment,
    )
    db.add(note)
    conversation.last_message_at = moment
    await db.flush()
    return note


def consent_keyword(body: str) -> tuple[str, str] | None:
    """(status, keyword) when the whole message is an opt-out or opt-in keyword, otherwise None."""
    word = body.strip().upper()
    if word in STOP_KEYWORDS:
        return ConsentStatusEnum.REVOKED, word
    if word in START_KEYWORDS:
        return ConsentStatusEnum.GRANTED, word
    return None


async def find_or_create_sms_contact(
    db: AsyncSession, tenant_id: UUID, raw_from: str, moment, source: str = "sms"
) -> Contact:
    """The contact who texted. An unknown number becomes a contact so the conversation has an owner."""
    e164 = normalize_e164(raw_from)
    if e164 is None:
        raise ValueError("The sender number is not a valid phone number")
    result = await db.execute(
        select(Contact).where(Contact.tenant_id == tenant_id, Contact.phone.in_(lookup_variants(e164))).limit(1)
    )
    contact = result.scalar_one_or_none()
    if contact is None:
        contact = Contact(
            tenant_id=tenant_id,
            first_name=e164,
            phone=e164,
            source=source,
            is_active=True,
            tags=[],
            custom_fields={},
        )
        db.add(contact)
        await db.flush()
    return contact


async def record_inbound_sms(
    db: AsyncSession,
    *,
    tenant_id: UUID,
    raw_from: str,
    body: str,
    provider_message_id: str,
    moment,
    channel: str = MessageChannelEnum.SMS,
) -> Message:
    """Store an inbound text or WhatsApp message once per provider id.

    STOP and START keywords change consent for the channel the message arrived on.
    """
    if channel not in (MessageChannelEnum.SMS, MessageChannelEnum.WHATSAPP):
        raise ValueError("Inbound texts arrive by SMS or WhatsApp only")
    existing = (
        await db.execute(select(Message).where(Message.provider_message_id == provider_message_id))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    source = "whatsapp" if channel == MessageChannelEnum.WHATSAPP else "sms"
    contact = await find_or_create_sms_contact(db, tenant_id, raw_from, moment, source=source)
    keyword = consent_keyword(body)
    if keyword is not None:
        status, word = keyword
        await record_consent(
            db,
            tenant_id=tenant_id,
            contact_id=contact.id,
            channel=CONSENT_FOR_CHANNEL[channel],
            status=status,
            source=f"{source}_keyword",
            evidence=f"Inbound message '{word}'",
            recorded_by_user_id=None,
        )
    conversation = await get_or_create_conversation(db, tenant_id, contact, channel)
    message = Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        direction=MessageDirectionEnum.INBOUND,
        channel=channel,
        status=MessageStatusEnum.RECEIVED,
        body=body,
        provider_message_id=provider_message_id,
        created_at=moment,
    )
    db.add(message)
    conversation.unread_count += 1
    conversation.last_message_at = moment
    if conversation.status == ConversationStatusEnum.CLOSED:
        conversation.status = ConversationStatusEnum.OPEN
    await db.flush()
    return message


def next_status(current: str, incoming: str) -> str:
    """Apply a provider status without moving backwards or un-failing a message."""
    if current == MessageStatusEnum.FAILED:
        return current
    if incoming == MessageStatusEnum.FAILED:
        # A message that was delivered cannot be reported undelivered later; keep the stronger fact.
        return current if current in (MessageStatusEnum.DELIVERED, MessageStatusEnum.READ) else incoming
    if _RANK.get(incoming, -1) > _RANK.get(current, -1):
        return incoming
    return current


async def apply_status_callback(
    db: AsyncSession, *, tenant_id: UUID, provider_message_id: str, twilio_status: str
) -> Message | None:
    """Update a message from a Twilio status callback. Unknown messages and unknown states are ignored."""
    target = _TWILIO_STATUS.get(twilio_status.strip().lower())
    if target is None:
        return None
    message = (
        await db.execute(
            select(Message).where(
                Message.tenant_id == tenant_id,
                Message.provider_message_id == provider_message_id,
            )
        )
    ).scalar_one_or_none()
    if message is None:
        return None
    message.status = next_status(message.status, target)
    return message
