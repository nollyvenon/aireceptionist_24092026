"""AI-drafted campaign content. A draft is text for a person to read and edit, never a message.

The feature is behind AI_FEATURES_ENABLED, which is off by default and acts as the kill switch. A
draft uses the workspace's own OpenAI key. The output is parsed strictly, length-checked, and
returned flagged as AI-generated. Nothing here sends, schedules or stores anything.
"""

import asyncio
import json
import logging
import re

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import MessageChannelEnum
from app.services import platform_flags
from app.services.workspace_clients import build_ai_service

logger = logging.getLogger(__name__)

MAX_BRIEF_CHARACTERS = 1000
MAX_TEXT_CHARACTERS_SMS = 1600
MAX_SUBJECT_CHARACTERS = 255
MAX_BODY_CHARACTERS_EMAIL = 20000
DRAFT_MAX_TOKENS = 700
DRAFT_TEMPERATURE = 0.6
FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)

SYSTEM_PROMPT = (
    "You write one customer message for a small business. Reply with only a JSON object with the keys "
    '"subject" and "body". For email, "subject" is a short subject line. For text messages, "subject" '
    'is an empty string and "body" is under 300 characters. Use only facts the brief states. Never '
    "invent prices, discounts, dates or promises."
)


class AIDraftDisabledError(Exception):
    """The administrator has switched AI drafting off."""


class AIDraftError(Exception):
    """The provider did not return a usable draft."""


def _parse(raw: str, channel: str) -> dict[str, str]:
    text = FENCE.sub("", (raw or "").strip()).strip()
    try:
        data = json.loads(text)
    except ValueError as exc:
        raise AIDraftError("The AI draft was not in the expected format. Try again or write it by hand.") from exc
    if not isinstance(data, dict):
        raise AIDraftError("The AI draft was not in the expected format. Try again or write it by hand.")
    body = data.get("body")
    subject = data.get("subject", "")
    if not isinstance(body, str) or not body.strip():
        raise AIDraftError("The AI draft had no message text. Try again or write it by hand.")
    if not isinstance(subject, str):
        subject = ""
    body = body.strip()
    subject = subject.strip()
    if channel == MessageChannelEnum.EMAIL:
        if not subject:
            raise AIDraftError("The AI draft had no subject line. Add one by hand.")
        if len(subject) > MAX_SUBJECT_CHARACTERS or len(body) > MAX_BODY_CHARACTERS_EMAIL:
            raise AIDraftError("The AI draft is too long for an email. Try a shorter brief.")
        return {"subject": subject, "body": body}
    if len(body) > MAX_TEXT_CHARACTERS_SMS:
        raise AIDraftError("The AI draft is too long for a text message. Try a shorter brief.")
    return {"subject": "", "body": body}


async def draft_campaign_content(db: AsyncSession, tenant_id, *, brief: str, channel: str) -> dict:
    """A draft subject and body for a campaign. Raises AIDraftDisabledError when the kill switch is off."""
    if not await platform_flags.ai_drafts_enabled(db):
        raise AIDraftDisabledError("AI drafting is switched off on this server.")
    cleaned = brief.strip()
    if not cleaned or len(cleaned) > MAX_BRIEF_CHARACTERS:
        raise AIDraftError(f"A brief must be between 1 and {MAX_BRIEF_CHARACTERS} characters")
    ai = await build_ai_service(db, tenant_id)
    user_message = f"Channel: {channel}\nBrief: {cleaned}"
    try:
        raw = await asyncio.to_thread(
            ai.generate_response,
            [{"role": "user", "content": user_message}],
            SYSTEM_PROMPT,
            DRAFT_TEMPERATURE,
            DRAFT_MAX_TOKENS,
        )
    except Exception as exc:  # noqa: BLE001 - provider failures are reported as one draft error
        logger.error("AI drafting failed for tenant %s: %s", tenant_id, type(exc).__name__)
        raise AIDraftError("The AI provider did not return a draft. Try again later or write it by hand.") from exc
    draft = _parse(raw, channel)
    return {**draft, "ai_generated": True}
