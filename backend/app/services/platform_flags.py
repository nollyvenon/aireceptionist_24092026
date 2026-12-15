"""Platform-wide switches a platform administrator controls from the admin panel.

The AI drafting switch is stored encrypted in platform_settings. When no administrator has set it yet, the
AI_FEATURES_ENABLED environment default applies. If the stored value cannot be opened, drafting stays off (fail closed).
"""

import logging
from uuid import UUID

from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.models.models import PlatformSetting
from app.security.secret_box import SecretBoxError, get_secret_box

logger = logging.getLogger(__name__)

AI_DRAFTS_KEY = "ai_drafts"


class PlatformFlagError(Exception):
    """A stored platform switch could not be read."""


async def _row(db: AsyncSession, key: str) -> PlatformSetting | None:
    return (await db.execute(select(PlatformSetting).where(PlatformSetting.key == key))).scalar_one_or_none()


async def ai_drafts_stored(db: AsyncSession) -> bool | None:
    """The administrator's choice, or None when no choice has been saved yet."""
    row = await _row(db, AI_DRAFTS_KEY)
    if row is None:
        return None
    try:
        values = get_secret_box().open(row.value_encrypted)
    except SecretBoxError as exc:
        logger.error("Stored AI drafting switch cannot be opened with the current encryption key")
        raise PlatformFlagError(
            "The saved AI drafting switch cannot be read. A platform administrator must set it again."
        ) from exc
    return values.get("enabled") == "true"


async def ai_drafts_enabled(db: AsyncSession) -> bool:
    """Whether AI drafting is on. An unreadable saved switch counts as off."""
    try:
        stored = await ai_drafts_stored(db)
    except PlatformFlagError:
        return False
    return settings.AI_FEATURES_ENABLED if stored is None else stored


async def save_ai_drafts(db: AsyncSession, enabled: bool, updated_by: UUID) -> None:
    token = get_secret_box().seal({"enabled": "true" if enabled else "false"})
    row = await _row(db, AI_DRAFTS_KEY)
    if row is None:
        db.add(PlatformSetting(key=AI_DRAFTS_KEY, value_encrypted=token, updated_by=updated_by))
    else:
        row.value_encrypted = token
        row.updated_by = updated_by
    await db.flush()
