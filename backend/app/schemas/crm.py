"""Request and response schemas for the CRM core (companies, leads, pipelines, deals, tasks, activities)."""

from __future__ import annotations

import re
from datetime import date, datetime, timezone
from decimal import Decimal
from typing import Annotated, Any, Dict, List, Optional
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.models.models import ActivityKindEnum, LeadStatusEnum

STAGE_KEY_PATTERN = re.compile(r"^[a-z][a-z0-9_]{0,49}$")
CURRENCY_PATTERN = re.compile(r"^[A-Z]{3}$")
DEFAULT_STAGES = [
    {"key": "new", "name": "New", "probability": 10},
    {"key": "qualified", "name": "Qualified", "probability": 25},
    {"key": "proposal", "name": "Proposal", "probability": 50},
    {"key": "negotiation", "name": "Negotiation", "probability": 75},
]


def _naive_utc(value: Optional[datetime]) -> Optional[datetime]:
    """Stored datetimes are naive UTC. An offset-aware value is converted to UTC and the offset is dropped."""
    if value is None or value.tzinfo is None:
        return value
    return value.astimezone(timezone.utc).replace(tzinfo=None)


def _clean_text(value: Optional[str]) -> Optional[str]:
    if value is None:
        return None
    stripped = value.strip()
    return stripped or None


# ==================== Companies ====================

class CompanyCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=255)
    industry: Optional[str] = Field(None, max_length=100)
    website: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=255)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    employee_count: Optional[int] = Field(None, ge=0)
    annual_revenue: Optional[float] = Field(None, ge=0)
    tags: List[str] = Field(default_factory=list, max_length=50)
    custom_fields: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class CompanyUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=255)
    industry: Optional[str] = Field(None, max_length=100)
    website: Optional[str] = Field(None, max_length=500)
    phone: Optional[str] = Field(None, max_length=20)
    email: Optional[str] = Field(None, max_length=255)
    city: Optional[str] = Field(None, max_length=100)
    country: Optional[str] = Field(None, max_length=100)
    employee_count: Optional[int] = Field(None, ge=0)
    annual_revenue: Optional[float] = Field(None, ge=0)
    tags: Optional[List[str]] = Field(None, max_length=50)
    custom_fields: Optional[Dict[str, Any]] = None

    @field_validator("name")
    @classmethod
    def _name_not_blank(cls, value: Optional[str]) -> Optional[str]:
        # A company always has a name, so an explicit null is refused rather than written to the database.
        if value is None:
            raise ValueError("name must not be null")
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("name must not be blank")
        return cleaned


class CompanyResponse(BaseModel):
    id: UUID
    name: str
    industry: Optional[str]
    website: Optional[str]
    phone: Optional[str]
    email: Optional[str]
    city: Optional[str]
    country: Optional[str]
    employee_count: Optional[int]
    annual_revenue: Optional[float]
    tags: List[str]
    custom_fields: Dict[str, Any]
    is_active: bool
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class CompanyListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[CompanyResponse]


# ==================== Leads ====================

class LeadCreate(BaseModel):
    first_name: str = Field(..., min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    phone: Optional[str] = Field(None, max_length=20)
    company_name: Optional[str] = Field(None, max_length=255)
    source: Optional[str] = Field(None, max_length=100)
    owner_id: Optional[UUID] = None
    custom_fields: Dict[str, Any] = Field(default_factory=dict)

    @field_validator("first_name")
    @classmethod
    def _first_name_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("first_name must not be blank")
        return cleaned


class LeadUpdate(BaseModel):
    first_name: Optional[str] = Field(None, min_length=1, max_length=100)
    last_name: Optional[str] = Field(None, max_length=100)
    email: Optional[str] = Field(None, max_length=255)
    phone: Optional[str] = Field(None, max_length=20)
    company_name: Optional[str] = Field(None, max_length=255)
    source: Optional[str] = Field(None, max_length=100)
    status: Optional[str] = None
    owner_id: Optional[UUID] = None
    score_override: Optional[int] = Field(None, ge=0, le=100)
    custom_fields: Optional[Dict[str, Any]] = None

    @field_validator("status")
    @classmethod
    def _known_status(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and value not in LeadStatusEnum.ALL:
            raise ValueError(f"status must be one of {', '.join(LeadStatusEnum.ALL)}")
        return value


class ScoreFactor(BaseModel):
    rule: str
    points: int


class LeadResponse(BaseModel):
    id: UUID
    first_name: str
    last_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    company_name: Optional[str]
    source: Optional[str]
    status: str
    owner_id: Optional[UUID]
    contact_id: Optional[UUID]
    score: int
    score_override: Optional[int]
    effective_score: int
    score_factors: List[ScoreFactor]
    custom_fields: Dict[str, Any]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class LeadListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[LeadResponse]


class LeadConversionResponse(BaseModel):
    lead: LeadResponse
    contact_id: UUID
    company_id: Optional[UUID]


# ==================== Pipelines ====================

class PipelineStage(BaseModel):
    key: str
    name: str = Field(..., min_length=1, max_length=100)
    probability: int = Field(..., ge=0, le=100)

    @field_validator("key")
    @classmethod
    def _key_format(cls, value: str) -> str:
        if not STAGE_KEY_PATTERN.match(value):
            raise ValueError("stage key must start with a letter and use lowercase letters, digits or underscores")
        return value


def _unique_stage_keys(stages: List[PipelineStage]) -> List[PipelineStage]:
    keys = [stage.key for stage in stages]
    if len(keys) != len(set(keys)):
        raise ValueError("stage keys must be unique")
    return stages


class PipelineCreate(BaseModel):
    name: str = Field(..., min_length=1, max_length=100)
    stages: List[PipelineStage] = Field(default_factory=lambda: [PipelineStage(**s) for s in DEFAULT_STAGES], min_length=1, max_length=12)

    @field_validator("stages")
    @classmethod
    def _unique(cls, value: List[PipelineStage]) -> List[PipelineStage]:
        return _unique_stage_keys(value)


class PipelineUpdate(BaseModel):
    name: Optional[str] = Field(None, min_length=1, max_length=100)
    stages: Optional[List[PipelineStage]] = Field(None, min_length=1, max_length=12)

    @field_validator("stages")
    @classmethod
    def _unique(cls, value: Optional[List[PipelineStage]]) -> Optional[List[PipelineStage]]:
        return None if value is None else _unique_stage_keys(value)


class PipelineResponse(BaseModel):
    id: UUID
    name: str
    stages: List[PipelineStage]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


# ==================== Deals ====================

class DealCreate(BaseModel):
    pipeline_id: UUID
    title: str = Field(..., min_length=1, max_length=255)
    stage_key: Optional[str] = Field(None, max_length=50)
    amount: Optional[Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]] = None
    currency: str = Field("USD", min_length=3, max_length=3)
    contact_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    owner_id: Optional[UUID] = None
    expected_close_date: Optional[date] = None

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: str) -> str:
        if not CURRENCY_PATTERN.match(value):
            raise ValueError("currency must be a three-letter ISO code in capitals")
        return value


class DealUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    amount: Optional[Annotated[Decimal, Field(ge=0, max_digits=14, decimal_places=2)]] = None
    currency: Optional[str] = Field(None, min_length=3, max_length=3)
    contact_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    owner_id: Optional[UUID] = None
    expected_close_date: Optional[date] = None

    @field_validator("currency")
    @classmethod
    def _currency(cls, value: Optional[str]) -> Optional[str]:
        if value is not None and not CURRENCY_PATTERN.match(value):
            raise ValueError("currency must be a three-letter ISO code in capitals")
        return value


class DealStageMove(BaseModel):
    stage_key: str = Field(..., min_length=1, max_length=50)


class DealLost(BaseModel):
    reason: str = Field(..., min_length=1, max_length=255)

    @field_validator("reason")
    @classmethod
    def _reason_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("reason must not be blank")
        return cleaned


class DealResponse(BaseModel):
    id: UUID
    pipeline_id: UUID
    title: str
    stage_key: str
    amount: Optional[Decimal]
    currency: str
    probability: int
    status: str
    lost_reason: Optional[str]
    contact_id: Optional[UUID]
    company_id: Optional[UUID]
    owner_id: Optional[UUID]
    expected_close_date: Optional[date]
    stage_history: List[Dict[str, Any]]
    closed_at: Optional[datetime]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class DealListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[DealResponse]


class StageForecast(BaseModel):
    stage_key: str
    stage_name: str
    open_deals: int
    amount: Decimal
    weighted_amount: Decimal


class ForecastResponse(BaseModel):
    pipeline_id: UUID
    currency: str
    open_deals: int
    open_amount: Decimal
    weighted_open_amount: Decimal
    won_deals: int
    won_amount: Decimal
    lost_deals: int
    lost_amount: Decimal
    win_rate_percent: Optional[Decimal]
    by_stage: List[StageForecast]


# ==================== Tasks ====================

class TaskCreate(BaseModel):
    title: str = Field(..., min_length=1, max_length=255)
    due_at: Optional[datetime] = None
    assignee_id: Optional[UUID] = None
    contact_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    deal_id: Optional[UUID] = None

    @field_validator("title")
    @classmethod
    def _title_not_blank(cls, value: str) -> str:
        cleaned = value.strip()
        if not cleaned:
            raise ValueError("title must not be blank")
        return cleaned

    @field_validator("due_at")
    @classmethod
    def _due_naive_utc(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _naive_utc(value)


class TaskUpdate(BaseModel):
    title: Optional[str] = Field(None, min_length=1, max_length=255)
    due_at: Optional[datetime] = None
    assignee_id: Optional[UUID] = None
    contact_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    deal_id: Optional[UUID] = None

    @field_validator("due_at")
    @classmethod
    def _due_naive_utc(cls, value: Optional[datetime]) -> Optional[datetime]:
        return _naive_utc(value)


class TaskResponse(BaseModel):
    id: UUID
    title: str
    due_at: Optional[datetime]
    status: str
    assignee_id: Optional[UUID]
    contact_id: Optional[UUID]
    company_id: Optional[UUID]
    deal_id: Optional[UUID]
    completed_at: Optional[datetime]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class TaskListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[TaskResponse]


# ==================== Activities ====================

class ActivityCreate(BaseModel):
    kind: str = Field(..., min_length=1, max_length=20)
    subject: Optional[str] = Field(None, max_length=255)
    body: Optional[str] = Field(None, max_length=10000)
    contact_id: Optional[UUID] = None
    company_id: Optional[UUID] = None
    deal_id: Optional[UUID] = None

    @field_validator("kind")
    @classmethod
    def _manual_kind(cls, value: str) -> str:
        if value not in ActivityKindEnum.MANUAL:
            raise ValueError(f"kind must be one of {', '.join(ActivityKindEnum.MANUAL)}")
        return value

    @model_validator(mode="after")
    def _needs_content(self) -> "ActivityCreate":
        if not (_clean_text(self.subject) or _clean_text(self.body)):
            raise ValueError("an activity needs a subject or a body")
        return self


class ActivityResponse(BaseModel):
    id: UUID
    kind: str
    subject: Optional[str]
    body: Optional[str]
    contact_id: Optional[UUID]
    company_id: Optional[UUID]
    deal_id: Optional[UUID]
    created_by: Optional[UUID]
    created_at: datetime

    model_config = ConfigDict(from_attributes=True)


class ActivityListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: List[ActivityResponse]


# ==================== Contact tools ====================

class ContactImportRequest(BaseModel):
    csv_text: str = Field(..., min_length=1, max_length=1_000_000)
    dry_run: bool = True


class ImportRowError(BaseModel):
    line: int
    message: str


class ContactImportResponse(BaseModel):
    dry_run: bool
    rows: int
    created: int
    skipped_duplicates: int
    invalid: List[ImportRowError]


class DuplicateContact(BaseModel):
    id: UUID
    first_name: str
    last_name: Optional[str]
    email: Optional[str]
    phone: Optional[str]
    is_active: bool


class DuplicateGroup(BaseModel):
    match: str
    value: str
    contacts: List[DuplicateContact]


class DuplicateListResponse(BaseModel):
    groups: List[DuplicateGroup]


class Timeline360Response(BaseModel):
    contact: Dict[str, Any]
    company: Optional[Dict[str, Any]]
    deals: List[Dict[str, Any]]
    open_tasks: List[Dict[str, Any]]
    activities: List[Dict[str, Any]]
    appointments: List[Dict[str, Any]]
    calls: List[Dict[str, Any]]
