"""Request and response shapes for the inbox, campaigns, tracking, templates and AI drafts."""

from datetime import date, datetime
from typing import Dict, List, Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.models import MessageChannelEnum
from app.services.tracking import TrackingError, validate_target_url

MAX_SMS_CHARACTERS = 1600
MAX_EMAIL_CHARACTERS = 20000
MAX_NOTE_CHARACTERS = 5000
MAX_UTM_CHARACTERS = 100
MAX_BRIEF_CHARACTERS = 1000
MAX_CALENDAR_DAYS = 92
MAX_GOAL_TARGET = 100000

ChannelName = Literal["sms", "email", "whatsapp"]
ConversationStatusName = Literal["open", "closed"]
PriorityName = Literal["normal", "high"]
QueueName = Literal["all", "unassigned", "mine"]
GoalName = Literal["reply", "appointment"]

UTM_FIELDS = ("utm_source", "utm_medium", "utm_campaign", "utm_content")


def _not_blank(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


def _blank_to_none(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    cleaned = value.strip()
    return cleaned or None


def check_channel_content(channel: str, subject: Optional[str], body: str) -> None:
    """Email needs a subject and allows long bodies. Texts are limited to one message's length."""
    if channel == MessageChannelEnum.EMAIL:
        if not subject or not subject.strip():
            raise ValueError("An email needs a subject")
    elif len(body) > MAX_SMS_CHARACTERS:
        raise ValueError(f"A {channel} body is limited to {MAX_SMS_CHARACTERS} characters")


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


class CampaignTracking(BaseModel):
    """The destination link and UTM parameters, and the conversion goal. Every field is optional."""

    model_config = ConfigDict(extra="forbid")

    target_url: Optional[str] = Field(None, max_length=500)
    utm_source: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_medium: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_campaign: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_content: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    goal_type: Optional[GoalName] = None
    goal_target: Optional[int] = Field(None, ge=1, le=MAX_GOAL_TARGET)

    @field_validator("target_url")
    @classmethod
    def _valid_link(cls, value: Optional[str]) -> Optional[str]:
        try:
            return validate_target_url(_blank_to_none(value))
        except TrackingError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator(*UTM_FIELDS)
    @classmethod
    def _utm_blank_is_none(cls, value: Optional[str]) -> Optional[str]:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _goal_is_complete(self) -> "CampaignTracking":
        if (self.goal_type is None) != (self.goal_target is None):
            raise ValueError("A goal needs both a type and a target")
        return self


class CampaignCreate(CampaignTracking):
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
        check_channel_content(self.channel, self.subject, self.body)
        return self


class CampaignUpdate(BaseModel):
    """Editable only while the campaign is a draft. Only the fields that are sent change."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=1, max_length=150)
    channel: Optional[ChannelName] = None
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, min_length=1, max_length=MAX_EMAIL_CHARACTERS)
    segment: Optional[CampaignSegment] = None
    target_url: Optional[str] = Field(None, max_length=500)
    utm_source: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_medium: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_campaign: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    utm_content: Optional[str] = Field(None, max_length=MAX_UTM_CHARACTERS)
    goal_type: Optional[GoalName] = None
    goal_target: Optional[int] = Field(None, ge=1, le=MAX_GOAL_TARGET)

    @field_validator("name", "body")
    @classmethod
    def _not_blank_when_sent(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _not_blank(value)

    @field_validator("target_url")
    @classmethod
    def _valid_link(cls, value: Optional[str]) -> Optional[str]:
        try:
            return validate_target_url(_blank_to_none(value))
        except TrackingError as exc:
            raise ValueError(str(exc)) from exc

    @field_validator(*UTM_FIELDS)
    @classmethod
    def _utm_blank_is_none(cls, value: Optional[str]) -> Optional[str]:
        return _blank_to_none(value)


class CampaignScheduleRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    scheduled_at: Optional[datetime] = None


class CampaignGoalResponse(BaseModel):
    type: str
    target: int
    achieved: int
    met: bool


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
    target_url: Optional[str] = None
    tracked_url: Optional[str] = None
    utm: Dict[str, str] = Field(default_factory=dict)
    goal: Optional[CampaignGoalResponse] = None


class CampaignListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[CampaignResponse]


class CampaignAudienceResponse(BaseModel):
    matched: int
    eligible: int
    blocked: Dict[str, int]


class CampaignCalendarItem(BaseModel):
    id: UUID
    name: str
    channel: str
    status: str
    when: datetime


class CampaignCalendarResponse(BaseModel):
    start: date
    end: date
    items: List[CampaignCalendarItem]


class TemplateCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(..., min_length=1, max_length=150)
    channel: ChannelName
    subject: Optional[str] = Field(None, max_length=255)
    body: str = Field(..., min_length=1, max_length=MAX_EMAIL_CHARACTERS)

    @field_validator("name", "body")
    @classmethod
    def _not_blank_fields(cls, value: str) -> str:
        return _not_blank(value)

    @field_validator("subject")
    @classmethod
    def _subject_blank_is_none(cls, value: Optional[str]) -> Optional[str]:
        return _blank_to_none(value)

    @model_validator(mode="after")
    def _channel_limits(self) -> "TemplateCreate":
        check_channel_content(self.channel, self.subject, self.body)
        return self


class TemplateUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: Optional[str] = Field(None, min_length=1, max_length=150)
    channel: Optional[ChannelName] = None
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, min_length=1, max_length=MAX_EMAIL_CHARACTERS)

    @field_validator("name", "body")
    @classmethod
    def _not_blank_when_sent(cls, value: Optional[str]) -> Optional[str]:
        return None if value is None else _not_blank(value)

    @field_validator("subject")
    @classmethod
    def _subject_blank_is_none(cls, value: Optional[str]) -> Optional[str]:
        return _blank_to_none(value)


class TemplateResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    channel: str
    subject: Optional[str] = None
    body: str
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class TemplateListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[TemplateResponse]


class AIDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    brief: str = Field(..., min_length=1, max_length=MAX_BRIEF_CHARACTERS)
    channel: ChannelName

    @field_validator("brief")
    @classmethod
    def _brief_not_blank(cls, value: str) -> str:
        return _not_blank(value)


class AIDraftResponse(BaseModel):
    subject: str
    body: str
    ai_generated: bool = True
    note: str = "Written by AI. Review and edit it before you send it. Nothing is sent from this draft."
