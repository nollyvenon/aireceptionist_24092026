"""Request and response shapes for the inbox and campaigns."""

from datetime import datetime
from typing import Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.models import MessageChannelEnum

MAX_SMS_CHARACTERS = 1600
MAX_EMAIL_CHARACTERS = 20000
MAX_NOTE_CHARACTERS = 5000

ChannelName = Literal["sms", "email", "whatsapp"]
ConversationStatusName = Literal["open", "closed"]
PriorityName = Literal["normal", "high"]


def _not_blank(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


class ConversationUpdate(BaseModel):
    """Only the fields that are sent change. assignee_id may be sent as null to unassign."""

    model_config = ConfigDict(extra="forbid")

    status: Optional[ConversationStatusName] = None
    priority: Optional[PriorityName] = None
    assignee_id: Optional[UUID] = None


class MessageCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(..., min_length=1, max_length=MAX_EMAIL_CHARACTERS)
    subject: Optional[str] = Field(None, max_length=255)

    @field_validator("body")
    @classmethod
    def _body_not_blank(cls, value: str) -> str:
        return _not_blank(value)


class NoteCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    body: str = Field(..., min_length=1, max_length=MAX_NOTE_CHARACTERS)

    @field_validator("body")
    @classmethod
    def _body_not_blank(cls, value: str) -> str:
        return _not_blank(value)


class MessageResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    direction: str
    channel: str
    status: str
    body: str
    subject: Optional[str] = None
    error: Optional[str] = None
    author_user_id: Optional[UUID] = None
    campaign_id: Optional[UUID] = None
    created_at: Optional[datetime] = None


class ConversationResponse(BaseModel):
    id: UUID
    contact_id: UUID
    contact_name: str
    channel: str
    status: str
    priority: str
    assignee_id: Optional[UUID] = None
    unread_count: int
    last_message_at: Optional[datetime] = None


class ConversationListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ConversationResponse]


class ConversationDetailResponse(ConversationResponse):
    messages: List[MessageResponse]


class CampaignSegment(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag: Optional[str] = Field(None, min_length=1, max_length=50)
    lead_status: Optional[str] = Field(None, min_length=1, max_length=50)


class CampaignCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150)
    channel: ChannelName
    subject: Optional[str] = Field(None, max_length=255)
    body: str = Field(..., min_length=1, max_length=MAX_EMAIL_CHARACTERS)
    segment: CampaignSegment = Field(default_factory=CampaignSegment)

    @field_validator("name", "body")
    @classmethod
    def _not_blank_fields(cls, value: str) -> str:
        return _not_blank(value)

    @model_validator(mode="after")
    def _channel_limits(self) -> "CampaignCreate":
        if self.channel == MessageChannelEnum.EMAIL:
            if not self.subject or not self.subject.strip():
                raise ValueError("An email campaign needs a subject")
        elif len(self.body) > MAX_SMS_CHARACTERS:
            raise ValueError(f"A {self.channel} campaign body is limited to {MAX_SMS_CHARACTERS} characters")
        return self


class CampaignUpdate(BaseModel):
    """Editable only while the campaign is a draft. Only the fields that are sent change."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=1, max_length=150)
    channel: Optional[ChannelName] = None
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, min_length=1, max_length=MAX_EMAIL_CHARACTERS)
    segment: Optional[CampaignSegment] = None

    @field_validator("name", "body")
    @classmethod
    def _not_blank_when_sent(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _not_blank(value)


class CampaignScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_at: Optional[datetime] = None


class CampaignResponse(BaseModel):
    id: UUID
    name: str
    channel: str
    subject: Optional[str] = None
    body: str
    segment: dict
    status: str
    scheduled_at: Optional[datetime] = None
    started_at: Optional[datetime] = None
    completed_at: Optional[datetime] = None
    recipients: Dict[str, int]
    created_at: Optional[datetime] = None


class CampaignListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[CampaignResponse]


class CampaignAudienceResponse(BaseModel):
    matched: int
    eligible: int
    blocked: Dict[str, int]
