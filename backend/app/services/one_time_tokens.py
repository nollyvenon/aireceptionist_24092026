"""Single-use tokens for password reset, email verification and invitations.

A token is 256 random bits, shown once in an email. Only its SHA-256 is stored, so a leaked
table cannot be used to act on accounts. Tokens expire and are consumed exactly once.
"""

import hashlib
import secrets
from datetime import timedelta
from uuid import UUID, uuid4

from sqlalchemy import select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import OneTimeToken
from app.services.clock import utc_now

PURPOSE_PASSWORD_RESET = "password_reset"
PURPOSE_EMAIL_VERIFY = "email_verify"
PURPOSE_INVITATION = "invitation"

LIFETIMES = {
    PURPOSE_PASSWORD_RESET: timedelta(minutes=30),
    PURPOSE_EMAIL_VERIFY: timedelta(hours=24),
    PURPOSE_INVITATION: timedelta(days=7),
}


class InvalidTokenError(Exception):
    """The token is unknown, expired, already used, or was issued for another purpose."""


def _digest(raw: str) -> str:
    return hashlib.sha256(raw.encode("utf-8")).hexdigest()


async def issue_token(
    db: AsyncSession,
    *,
    purpose: str,
    tenant_id: UUID | None,
    user_id: UUID | None,
    payload: dict | None = None,
) -> tuple[str, UUID]:
    """Create a token. Returns the raw value (for the email only) and the record id.

    The caller commits with the rest of its change.
    """
    raw = secrets.token_urlsafe(32)
    now = utc_now()
    row = OneTimeToken(
        id=uuid4(),
        tenant_id=tenant_id,
        user_id=user_id,
        purpose=purpose,
        token_hash=_digest(raw),
        payload=payload,
        expires_at=now + LIFETIMES[purpose],
        created_at=now,
    )
    db.add(row)
    await db.flush()
    return raw, row.id


async def consume_token(db: AsyncSession, *, purpose: str, raw: str) -> OneTimeToken:
    """Mark the token used and return it. Each token works once; a concurrent use loses the race."""
    now = utc_now()
    result = await db.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.token_hash == _digest(raw),
            OneTimeToken.purpose == purpose,
            OneTimeToken.used_at.is_(None),
            OneTimeToken.expires_at > now,
        )
        .values(used_at=now)
        .returning(OneTimeToken.id)
    )
    row_id = result.scalar_one_or_none()
    if row_id is None:
        raise InvalidTokenError("Token is invalid or has expired")
    token = await db.get(OneTimeToken, row_id)
    await db.flush()
    return token


async def revoke_invitation(db: AsyncSession, tenant_id: UUID, invitation_id: UUID) -> bool:
    """Withdraw a pending invitation. Returns False when it does not exist or is no longer pending."""
    result = await db.execute(
        update(OneTimeToken)
        .where(
            OneTimeToken.id == invitation_id,
            OneTimeToken.tenant_id == tenant_id,
            OneTimeToken.purpose == PURPOSE_INVITATION,
            OneTimeToken.used_at.is_(None),
        )
        .values(used_at=utc_now())
        .returning(OneTimeToken.id)
    )
    found = result.scalar_one_or_none() is not None
    await db.flush()
    return found


async def pending_invitations(db: AsyncSession, tenant_id: UUID) -> list[OneTimeToken]:
    result = await db.execute(
        select(OneTimeToken)
        .where(
            OneTimeToken.tenant_id == tenant_id,
            OneTimeToken.purpose == PURPOSE_INVITATION,
            OneTimeToken.used_at.is_(None),
            OneTimeToken.expires_at > utc_now(),
        )
        .order_by(OneTimeToken.created_at.desc())
    )
    return list(result.scalars().all())
