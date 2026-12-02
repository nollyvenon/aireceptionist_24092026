"""Request and response shapes for outbound calls and consent."""

from datetime import datetime
from typing import Literal
from uuid import UUID

from pydantic import BaseModel, Field

ConsentChannel = Literal["voice", "sms", "email", "whatsapp"]
ConsentDecision = Literal["granted", "revoked"]


class OutboundCallCreate(BaseModel):
    contact_id: UUID
    phone_number_id: UUID
    purpose: str = Field(..., min_length=3, max_length=200, description="What the call is about, read to the caller")


class ConsentCreate(BaseModel):
    channel: ConsentChannel
    status: ConsentDecision
    source: str = Field(..., min_length=1, max_length=100, description="Where consent was given, e.g. web form, verbal")
    evidence: str | None = Field(None, max_length=500)


class ConsentResponse(BaseModel):
    id: UUID
    channel: str
    status: str
    source: str
    evidence: str | None
    recorded_by_user_id: UUID | None
    recorded_at: datetime

    model_config = {"from_attributes": True}


class ConsentStateResponse(BaseModel):
    current: dict[str, str | None]
    history: list[ConsentResponse]

