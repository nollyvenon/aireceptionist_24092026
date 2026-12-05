"""Merge fields in message and task text: {{entity.field}} is replaced by the entity's value.

Saving a rule rejects any placeholder the trigger cannot fill, so a message never goes out with a
blank where a name should be because of a typo. At send time a field that is genuinely empty
(a contact without an email, say) renders as an empty string.
"""

from __future__ import annotations

import re
from collections.abc import Mapping
from decimal import Decimal
from typing import Any

PLACEHOLDER = re.compile(r"\{\{\s*([^{}]*?)\s*\}\}")


def placeholders(text: str) -> list[str]:
    """The field names referenced in a text, in order of appearance, with duplicates kept."""
    return [match.group(1) for match in PLACEHOLDER.finditer(text)]


def format_value(value: Any) -> str:
    if value is None:
        return ""
    if isinstance(value, bool):
        return "yes" if value else "no"
    if isinstance(value, Decimal):
        return f"{value:.2f}"
    if isinstance(value, float):
        return f"{value:g}"
    if isinstance(value, (list, tuple)):
        return ", ".join(format_value(item) for item in value)
    return str(value)


def render(text: str, entities: Mapping[str, Mapping[str, Any] | None]) -> str:
    """Replace every placeholder. An entity that is absent or has no such field renders as empty."""

    def replace(match: re.Match[str]) -> str:
        entity, _, field = match.group(1).partition(".")
        values = entities.get(entity) or {}
        return format_value(values.get(field))

    return PLACEHOLDER.sub(replace, text)
