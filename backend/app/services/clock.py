"""Time helpers. The models store naive UTC datetimes, so every service uses these."""

from datetime import datetime, timezone


def utc_now() -> datetime:
    """The current time as a naive UTC datetime, matching the stored columns."""
    return datetime.now(timezone.utc).replace(tzinfo=None)
