"""Request and response models for the platform administration console."""

from datetime import datetime
from typing import Any, Literal
from uuid import UUID

from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator

from app.services.platform_query import to_naive_utc

PLAN_CODE_PATTERN = r"^[a-z][a-z0-9_]{1,49}$"
FLAG_KEY_PATTERN = r"^[a-z][a-z0-9_.]{2,63}$"
CURRENCY_PATTERN = r"^[A-Z]{3}$"
BACKUP_KINDS = ("database", "files")
LOG_LEVELS = ("info", "warning", "error")
BACKUP_HEALTH = ("ok", "stale", "failing", "unknown")


# ---------- Tenants ----------

class SuspendRequest(BaseModel):
    reason: str = Field(min_length=3, max_length=500)

    @field_validator("reason")
    @classmethod
    def _reason_has_content(cls, value: str) -> str:
        stripped = value.strip()
        if len(stripped) < 3:
            raise ValueError("A reason of at least 3 characters is required")
        return stripped


class PlanChangeRequest(BaseModel):
    plan: str = Field(pattern=PLAN_CODE_PATTERN)


class TenantSummary(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    name: str
    slug: str
    email: str
    plan: str
    is_active: bool
    suspended_at: datetime | None
    suspension_reason: str | None
    created_at: datetime | None


class TenantPage(BaseModel):
    items: list[TenantSummary]
    total: int
    limit: int
    offset: int


class UsageResponse(BaseModel):
    period_start: datetime
    calls_this_month: int
    calls_limit: int | None
    sms_sent_this_month: int
    sms_limit: int | None
    active_seats: int
    seat_limit: int | None
    phone_numbers: int


class TenantDetail(TenantSummary):
    usage: UsageResponse
    flags: dict[str, bool]


# ---------- Plans ----------

class PlanCreate(BaseModel):
    code: str = Field(pattern=PLAN_CODE_PATTERN)
    name: str = Field(min_length=1, max_length=100)
    monthly_price_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    currency: str = Field(default="USD", pattern=CURRENCY_PATTERN)
    calls_per_month: int = Field(ge=0, le=100_000_000)
    sms_per_month: int = Field(ge=0, le=100_000_000)
    max_seats: int = Field(ge=1, le=100_000)
    sort_order: int = Field(default=0, ge=0, le=1000)


class PlanUpdate(BaseModel):
    """Only the fields sent are changed. monthly_price_cents may be sent as null to mark a plan as priced by contract."""

    name: str | None = Field(default=None, min_length=1, max_length=100)
    monthly_price_cents: int | None = Field(default=None, ge=0, le=100_000_000)
    currency: str | None = Field(default=None, pattern=CURRENCY_PATTERN)
    calls_per_month: int | None = Field(default=None, ge=0, le=100_000_000)
    sms_per_month: int | None = Field(default=None, ge=0, le=100_000_000)
    max_seats: int | None = Field(default=None, ge=1, le=100_000)
    sort_order: int | None = Field(default=None, ge=0, le=1000)
    is_active: bool | None = None


class PlanResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    code: str
    name: str
    monthly_price_cents: int | None
    currency: str
    calls_per_month: int
    sms_per_month: int
    max_seats: int
    is_active: bool
    sort_order: int
    created_at: datetime
    updated_at: datetime


# ---------- Feature flags ----------

class FeatureFlagUpsert(BaseModel):
    is_enabled: bool
    description: str | None = Field(default=None, max_length=500)


class OverrideRequest(BaseModel):
    is_enabled: bool


class FeatureFlagOverrideResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    tenant_id: UUID
    is_enabled: bool


class FeatureFlagResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    key: str
    description: str
    is_enabled: bool
    overrides: list[FeatureFlagOverrideResponse]
    created_at: datetime
    updated_at: datetime


class EffectiveFlagsResponse(BaseModel):
    flags: dict[str, bool]


# ---------- Logs ----------

class SystemLogResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    level: str
    component: str
    message: str
    tenant_id: UUID | None
    details: dict[str, Any]
    created_at: datetime


class SystemLogPage(BaseModel):
    items: list[SystemLogResponse]
    total: int
    limit: int
    offset: int


class PlatformAuditResponse(BaseModel):
    id: UUID
    actor_user_id: UUID | None
    actor_email: str | None
    action: str
    target_type: str
    target_id: str
    tenant_id: UUID | None
    changes: dict[str, Any]
    ip_address: str | None
    user_agent: str | None
    created_at: datetime


class PlatformAuditPage(BaseModel):
    items: list[PlatformAuditResponse]
    total: int
    limit: int
    offset: int


# ---------- Backups ----------

class BackupReport(BaseModel):
    kind: Literal["database", "files"]
    status: Literal["succeeded", "failed"]
    started_at: datetime
    finished_at: datetime
    size_bytes: int | None = Field(default=None, ge=0)
    location: str | None = Field(default=None, max_length=500)
    error_message: str | None = Field(default=None, max_length=2000)

    @field_validator("started_at", "finished_at")
    @classmethod
    def _store_as_utc(cls, value: datetime) -> datetime:
        return to_naive_utc(value)

    @model_validator(mode="after")
    def _finish_follows_start(self) -> "BackupReport":
        if self.finished_at < self.started_at:
            raise ValueError("finished_at cannot be earlier than started_at")
        return self


class BackupRunResponse(BaseModel):
    model_config = ConfigDict(from_attributes=True)

    id: UUID
    kind: str
    status: str
    started_at: datetime
    finished_at: datetime
    size_bytes: int | None
    location: str | None
    error_message: str | None
    created_at: datetime


class BackupKindStatus(BaseModel):
    kind: str
    required: bool
    last_success_at: datetime | None
    latest_run: BackupRunResponse | None


class BackupStatusResponse(BaseModel):
    health: Literal["ok", "stale", "failing", "unknown"]
    max_age_hours: int
    kinds: list[BackupKindStatus]
    recent_runs: list[BackupRunResponse]
