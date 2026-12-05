"""Request and response shapes for the AI copilot."""

from datetime import datetime
from typing import Literal, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator

from app.services.copilot_service import Usage

MAX_INSTRUCTION_CHARACTERS = 500
MAX_DAILY_LIMIT = 10000

SUGGESTION_NOTE = "Written by AI from this record's facts. Check it before you act on it. Nothing is changed or sent."
SUMMARY_NOTE = "Written by AI from the call transcript. Check it against the call before you rely on it."
DRAFT_NOTE = "Written by AI. Review and edit it before you send it. Nothing is sent from this draft."

SuggestionChannel = Literal["call", "sms", "email", "task", "none"]
DraftChannel = Literal["sms", "email", "whatsapp"]


class NextActionSuggestion(BaseModel):
    title: str
    rationale: str
    channel: SuggestionChannel


class NextActionsResponse(BaseModel):
    suggestions: list[NextActionSuggestion]
    ai_generated: bool = True
    note: str = SUGGESTION_NOTE


class CallSummaryResponse(BaseModel):
    summary: str
    ai_generated: bool = True
    note: str = SUMMARY_NOTE


class ReplyDraftRequest(BaseModel):
    model_config = ConfigDict(extra="forbid")

    instruction: Optional[str] = Field(default=None, max_length=MAX_INSTRUCTION_CHARACTERS)

    @field_validator("instruction")
    @classmethod
    def _blank_to_none(cls, value: Optional[str]) -> Optional[str]:
        if value is None:
            return None
        cleaned = value.strip()
        return cleaned or None


class ReplyDraftResponse(BaseModel):
    channel: DraftChannel
    subject: str
    body: str
    ai_generated: bool = True
    note: str = DRAFT_NOTE


class LimitUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    daily_limit: int = Field(..., ge=0, le=MAX_DAILY_LIMIT)


class UsageResponse(BaseModel):
    daily_limit: int
    default_limit: int
    override: bool
    used_last_24h: int
    remaining: int

    @classmethod
    def from_usage(cls, usage: Usage) -> "UsageResponse":
        return cls(
            daily_limit=usage.daily_limit,
            default_limit=usage.default_limit,
            override=usage.override,
            used_last_24h=usage.used_last_24h,
            remaining=usage.remaining,
        )


class CopilotHistoryItem(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    feature: str
    subject_type: str
    subject_id: Optional[UUID]
    channel: Optional[str]
    status: str
    error_code: Optional[str]
    model: Optional[str]
    redactions: dict[str, int]
    prompt_characters: int
    output_characters: int
    user_id: Optional[UUID]
    created_at: Optional[datetime]
    completed_at: Optional[datetime]


class CopilotHistoryResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[CopilotHistoryItem]
