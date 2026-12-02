"""Receptionist configuration: business hours, retention, capacity and the spoken messages.

Settings live in tenant.settings["receptionist"]. Every value is validated here, so a bad
configuration is rejected when it is saved instead of failing during a live call.
"""

import re
from typing import Dict, List
from zoneinfo import ZoneInfo, ZoneInfoNotFoundError

from pydantic import BaseModel, Field, field_validator, model_validator

WEEKDAYS = ("mon", "tue", "wed", "thu", "fri", "sat", "sun")
_HH_MM = re.compile(r"^([01]\d|2[0-3]):[0-5]\d$")
MAX_WINDOWS_PER_DAY = 4


class TimeWindow(BaseModel):
    start: str = Field(..., description="Opening time, 24-hour HH:MM in the workspace timezone")
    end: str = Field(..., description="Closing time, 24-hour HH:MM, later than start")

    @field_validator("start", "end")
    @classmethod
    def _format(cls, value: str) -> str:
        if not _HH_MM.match(value):
            raise ValueError("Times must use 24-hour HH:MM format")
        return value

    @model_validator(mode="after")
    def _ordered(self) -> "TimeWindow":
        if self.end <= self.start:
            raise ValueError("A window must end after it starts")
        return self


class BusinessHours(BaseModel):
    enabled: bool = Field(False, description="When false the receptionist answers at any time")
    timezone: str = Field("UTC", max_length=64)
    windows: Dict[str, List[TimeWindow]] = Field(default_factory=dict)

    @field_validator("timezone")
    @classmethod
    def _known_zone(cls, value: str) -> str:
        try:
            ZoneInfo(value)
        except (ZoneInfoNotFoundError, ValueError) as exc:
            raise ValueError("timezone must be an IANA name such as Europe/London") from exc
        return value

    @field_validator("windows")
    @classmethod
    def _known_days(cls, value: Dict[str, List[TimeWindow]]) -> Dict[str, List[TimeWindow]]:
        unknown = set(value) - set(WEEKDAYS)
        if unknown:
            raise ValueError(f"Unknown day(s): {', '.join(sorted(unknown))}")
        for day, windows in value.items():
            if len(windows) > MAX_WINDOWS_PER_DAY:
                raise ValueError(f"At most {MAX_WINDOWS_PER_DAY} windows per day ({day})")
            ordered = sorted(windows, key=lambda window: window.start)
            for previous, current in zip(ordered, ordered[1:]):
                if current.start < previous.end:
                    raise ValueError(f"Windows overlap on {day}")
        return value

    @model_validator(mode="after")
    def _enabled_needs_hours(self) -> "BusinessHours":
        if self.enabled and not any(self.windows.get(day) for day in WEEKDAYS):
            raise ValueError("Add opening hours for at least one day, or turn business hours off")
        return self


class ReceptionistSettings(BaseModel):
    business_hours: BusinessHours = Field(default_factory=BusinessHours)
    recording_retention_days: int = Field(90, ge=1, le=3650)
    max_concurrent_calls: int = Field(5, ge=1, le=100)
    max_turns: int = Field(12, ge=2, le=60)
    disclosure_message: str = Field(
        "This call is answered by an automated AI assistant and may be recorded.",
        min_length=1,
        max_length=500,
    )
    closed_message: str = Field(
        "We are closed right now. Please call back during business hours.",
        min_length=1,
        max_length=500,
    )
    busy_message: str = Field(
        "All of our lines are busy right now. Please try again shortly.",
        min_length=1,
        max_length=500,
    )

    @classmethod
    def from_tenant_settings(cls, tenant_settings: dict | None) -> "ReceptionistSettings":
        """Read the saved configuration, falling back to the defaults for anything not set."""
        return cls.model_validate((tenant_settings or {}).get("receptionist", {}))
