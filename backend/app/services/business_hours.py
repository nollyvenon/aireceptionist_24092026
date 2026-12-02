"""Decides whether a workspace is open at a given moment."""

from datetime import datetime, timezone
from zoneinfo import ZoneInfo

from app.schemas.receptionist import WEEKDAYS, BusinessHours


def is_open(hours: BusinessHours, at: datetime) -> bool:
    """True when the workspace is open at `at`.

    `at` must be timezone-aware, or naive and in UTC. Business hours that are switched
    off mean the receptionist is always available.
    """
    if not hours.enabled:
        return True
    moment = at.replace(tzinfo=timezone.utc) if at.tzinfo is None else at
    local = moment.astimezone(ZoneInfo(hours.timezone))
    day = WEEKDAYS[local.weekday()]
    clock = local.strftime("%H:%M")
    return any(window.start <= clock < window.end for window in hours.windows.get(day, []))
