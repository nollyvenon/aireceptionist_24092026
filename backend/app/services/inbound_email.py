"""Inbound email replies. The provider posts each received message, signed with a shared secret.

The workspace is the local part of the recipient address (acme@inbound.example.com belongs to the
workspace with slug "acme"). A reply from a known address is filed under that contact. An unknown
sender becomes a contact so the conversation has an owner. Replies do not change consent: only the
person's own opt-in or opt-out does that. Each message is stored once per Message-ID.
"""

import hashlib
import hmac
from email.utils import parseaddr
from uuid import uuid4

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import (
    Contact,
    Conversation,
    ConversationStatusEnum,
    Message,
    MessageChannelEnum,
    MessageDirectionEnum,
    MessageStatusEnum,
)
from app.services.messaging import get_or_create_conversation

MAX_SUBJECT_CHARACTERS = 255
MAX_BODY_CHARACTERS = 20000


def verify_signature(secret: str, raw_body: bytes, signature: str) -> bool:
    """True when the signature is the HMAC-SHA256 of the raw body under the shared secret."""
    expected = hmac.new(secret.encode("utf-8"), raw_body, hashlib.sha256).hexdigest()
    return hmac.compare_digest(expected, (signature or "").strip().lower())


def workspace_slug_for(address: str, domain: str) -> str | None:
    """The workspace slug for a recipient address on the inbound domain, or None for any other address."""
    local, _, host = (address or "").strip().lower().rpartition("@")
    if not local or not domain or host != domain.strip().lower():
        return None
    return local


def normalize_sender(address: str) -> str:
    """The bare address from a From header. Providers send either "ada@example.com" or "Ada <ada@example.com>"."""
    _, bare = parseaddr(address or "")
    cleaned = bare.strip().lower()
    local, _, host = cleaned.rpartition("@")
    if not local or not host or "." not in host or any(ch.isspace() for ch in cleaned):
        raise ValueError("The sender is not a valid email address")
    return cleaned


async def _contact_for(db: AsyncSession, tenant_id, sender: str, moment) -> Contact:
    contact = (
        await db.execute(
            select(Contact)
            .where(Contact.tenant_id == tenant_id, func.lower(Contact.email) == sender)
            .limit(1)
        )
    ).scalar_one_or_none()
    if contact is None:
        contact = Contact(
            id=uuid4(),
            tenant_id=tenant_id,
            first_name=sender.rsplit("@", 1)[0][:100] or sender,
            email=sender,
            source="email",
            is_active=True,
            tags=[],
            custom_fields={},
            created_at=moment,
        )
        db.add(contact)
        await db.flush()
    return contact


async def record_inbound_email(
    db: AsyncSession,
    *,
    tenant_id,
    sender: str,
    subject: str,
    body: str,
    provider_message_id: str,
    moment,
) -> Message:
    """Store one inbound email reply. A Message-ID that is already stored changes nothing."""
    if not provider_message_id.strip():
        raise ValueError("The message has no Message-ID")
    existing = (
        await db.execute(select(Message).where(Message.provider_message_id == provider_message_id))
    ).scalar_one_or_none()
    if existing is not None:
        return existing
    address = normalize_sender(sender)
    contact = await _contact_for(db, tenant_id, address, moment)
    conversation: Conversation = await get_or_create_conversation(db, tenant_id, contact, MessageChannelEnum.EMAIL)
    message = Message(
        id=uuid4(),
        tenant_id=tenant_id,
        conversation_id=conversation.id,
        direction=MessageDirectionEnum.INBOUND,
        channel=MessageChannelEnum.EMAIL,
        status=MessageStatusEnum.RECEIVED,
        subject=(subject or "").strip()[:MAX_SUBJECT_CHARACTERS] or None,
        body=body.strip()[:MAX_BODY_CHARACTERS] or "(no text)",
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
