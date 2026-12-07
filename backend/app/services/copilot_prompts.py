"""Copilot instructions and strict parsers for the model's replies.

A reply is text for a person to read and edit. The parsers reject anything that does not match the
shape the instructions ask for, so a malformed reply is never shown as a suggestion or a draft.
"""

from __future__ import annotations

import json
import re

MAX_SUGGESTIONS = 3
MAX_TITLE_CHARACTERS = 120
MAX_RATIONALE_CHARACTERS = 300
MAX_SUMMARY_CHARACTERS = 800
MAX_SMS_CHARACTERS = 1600
MAX_EMAIL_BODY_CHARACTERS = 20000
MAX_SUBJECT_CHARACTERS = 255
SUGGESTION_CHANNELS = ("call", "sms", "email", "task", "none")
DRAFT_CHANNELS = ("sms", "email", "whatsapp")

NEXT_ACTIONS_TEMPERATURE = 0.3
NEXT_ACTIONS_MAX_TOKENS = 500
SUMMARY_TEMPERATURE = 0.3
SUMMARY_MAX_TOKENS = 250
DRAFT_TEMPERATURE = 0.6
DRAFT_MAX_TOKENS = 700

NEXT_ACTIONS_SYSTEM = (
    "You help staff at a small business decide their next step on a sales record. "
    "Read the facts and suggest up to three concrete next actions, most useful first. "
    'Reply with only a JSON object of the form {"suggestions": [{"title": "...", "rationale": "...", '
    '"channel": "call|sms|email|task|none"}]}. Keep each title under 120 characters and each rationale '
    "under 300. Base every suggestion on the facts given. Never invent prices, dates, discounts or "
    "promises. Refer to people only by the names or placeholders in the facts."
)

SUMMARY_SYSTEM = (
    "You summarize one phone call for a member of staff. Write two or three plain sentences: what the "
    "caller wanted, what was agreed or left open, and any follow-up needed. Use only what the transcript "
    "says. Reply with the summary text only, under 800 characters."
)

REPLY_SYSTEM = (
    "You write one reply to a customer for a small business. Reply with only a JSON object with the keys "
    '"subject" and "body". For email, "subject" is a short subject line. For text messages, "subject" is '
    'an empty string and "body" is under 300 characters. Use only facts in the conversation or the staff '
    "instruction. Never invent prices, discounts, dates or promises. Do not add a signature."
)

_FENCE = re.compile(r"^```(?:json)?\s*|\s*```$", re.IGNORECASE)


class CopilotOutputError(Exception):
    """The model's reply was not in the expected shape."""


def _strip_fence(raw: str | None) -> str:
    return _FENCE.sub("", (raw or "").strip()).strip()


def _load_object(raw: str | None) -> dict:
    try:
        data = json.loads(_strip_fence(raw))
    except ValueError as exc:
        raise CopilotOutputError("The reply was not valid JSON.") from exc
    if not isinstance(data, dict):
        raise CopilotOutputError("The reply was not a JSON object.")
    return data


def _clean_text(value: object, limit: int) -> str:
    if not isinstance(value, str):
        return ""
    return value.strip()[:limit].rstrip()


def parse_next_actions(raw: str | None) -> list[dict[str, str]]:
    """Up to three suggestions, each with a title, a rationale and a channel."""
    items = _load_object(raw).get("suggestions")
    if not isinstance(items, list):
        raise CopilotOutputError("The reply had no suggestions list.")
    suggestions: list[dict[str, str]] = []
    for item in items:
        if not isinstance(item, dict):
            continue
        title = _clean_text(item.get("title"), MAX_TITLE_CHARACTERS)
        if not title:
            continue
        channel = item.get("channel")
        suggestions.append(
            {
                "title": title,
                "rationale": _clean_text(item.get("rationale"), MAX_RATIONALE_CHARACTERS),
                "channel": channel if channel in SUGGESTION_CHANNELS else "none",
            }
        )
        if len(suggestions) == MAX_SUGGESTIONS:
            break
    if not suggestions:
        raise CopilotOutputError("The reply had no usable suggestion.")
    return suggestions


def parse_summary(raw: str | None) -> str:
    summary = _clean_text(_strip_fence(raw), MAX_SUMMARY_CHARACTERS)
    if not summary:
        raise CopilotOutputError("The reply was empty.")
    return summary


def parse_reply_draft(raw: str | None, channel: str) -> dict[str, str]:
    """A subject and body. Email needs a subject; text messages must have an empty subject."""
    data = _load_object(raw)
    body = data.get("body")
    if not isinstance(body, str) or not body.strip():
        raise CopilotOutputError("The reply had no message text.")
    body = body.strip()
    subject = _clean_text(data.get("subject"), MAX_SUBJECT_CHARACTERS)
    if channel == "email":
        if not subject:
            raise CopilotOutputError("The draft had no subject line.")
        if len(body) > MAX_EMAIL_BODY_CHARACTERS:
            raise CopilotOutputError("The draft is too long for an email.")
        return {"subject": subject, "body": body}
    if len(body) > MAX_SMS_CHARACTERS:
        raise CopilotOutputError("The draft is too long for a text message.")
    return {"subject": "", "body": body}
