"""Request and response shapes for push device registration. A push token is accepted but never returned."""

from datetime import datetime
from typing import Annotated, Literal
from uuid import UUID

from pydantic import BaseModel, StringConstraints

MAX_PUSH_TOKEN_CHARACTERS = 4096

PushToken = Annotated[
    str,
    StringConstraints(strip_whitespace=True, min_length=1, max_length=MAX_PUSH_TOKEN_CHARACTERS),
]


class DeviceRegister(BaseModel):
    push_token: PushToken
    platform: Literal["android", "ios"]


class DeviceResponse(BaseModel):
    id: UUID
    platform: str
    created_at: datetime | None
    last_seen_at: datetime | None


class PushTestResponse(BaseModel):
    delivered: int
    removed: int
    failed: int
