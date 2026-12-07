"""Shared query helpers for the platform console: paging limits and literal text matching."""

from datetime import datetime, timezone
from typing import overload

DEFAULT_PAGE_SIZE = 50
MAX_PAGE_SIZE = 200


def escape_like(value: str) -> str:
    """Escape LIKE wildcards so user text matches literally. Use together with escape="\\"."""
    return value.replace("\\", "\\\\").replace("%", "\\%").replace("_", "\\_")


def contains_pattern(value: str) -> str:
    """A LIKE pattern that matches the text anywhere in the column."""
    return f"%{escape_like(value)}%"


@overload
def to_naive_utc(value: datetime) -> datetime: ...


@overload
def to_naive_utc(value: None) -> None: ...


@overload
def to_naive_utc(value: datetime | None) -> datetime | None: ...


def to_naive_utc(value: datetime | None) -> datetime | None:
    """Store and compare times the way the models do: naive UTC."""
    if value is None:
        return None
    if value.tzinfo is not None:
        return value.astimezone(timezone.utc).replace(tzinfo=None)
    return value
