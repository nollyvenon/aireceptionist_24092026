"""Request and response shapes for automation rules, runs and notifications.

Shapes and types are checked here. Checks that need the catalog (which fields a trigger has, which
merge fields a message may use, whether a module is on) live in app.services.automations.rules.
"""

from __future__ import annotations

from datetime import datetime
from typing import Annotated, Literal, Optional, Union
from uuid import UUID

from pydantic import AfterValidator, BaseModel, ConfigDict, Field, model_validator

MAX_CONDITIONS = 10
MAX_ACTIONS = 10
MAX_SMS_CHARACTERS = 1600
MAX_EMAIL_CHARACTERS = 20000
MAX_NOTIFICATION_CHARACTERS = 2000
MAX_TASK_DUE_HOURS = 8760
TIME_PATTERN = r"^([01]\d|2[0-3]):[0-5]\d$"
FIELD_PATTERN = r"^[a-z_]+\.[a-z_]+$"

RunStatusName = Literal["queued", "running", "retrying", "succeeded", "failed", "skipped"]


def _not_blank(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("must not be blank")
    return cleaned


# Text that is trimmed and must not be empty after trimming.
NonBlank = Annotated[str, AfterValidator(_not_blank)]


class ScheduleSegmentIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    tag: Optional[str] = Field(None, min_length=1, max_length=100)
    lead_status: Optional[str] = Field(None, min_length=1, max_length=50)


class ScheduleConfigIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    frequency: Literal["hourly", "daily"]
    time: Optional[str] = Field(None, pattern=TIME_PATTERN)
    segment: ScheduleSegmentIn = Field(default_factory=ScheduleSegmentIn)

    @model_validator(mode="after")
    def _time_matches_frequency(self) -> "ScheduleConfigIn":
        if self.frequency == "daily" and self.time is None:
            raise ValueError("A daily rule needs a time, for example 09:00")
        if self.frequency == "hourly" and self.time is not None:
            raise ValueError("An hourly rule takes no time")
        return self


class ConditionIn(BaseModel):
    model_config = ConfigDict(extra="forbid")

    field: str = Field(..., min_length=3, max_length=60, pattern=FIELD_PATTERN)
    operator: Literal["eq", "neq", "contains", "gt", "gte", "lt", "lte", "is_set", "is_not_set"]
    value: Optional[Union[str, int, float]] = None


class SendSmsAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["send_sms"]
    body: NonBlank = Field(..., min_length=1, max_length=MAX_SMS_CHARACTERS)


class SendEmailAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["send_email"]
    subject: NonBlank = Field(..., min_length=1, max_length=255)
    body: NonBlank = Field(..., min_length=1, max_length=MAX_EMAIL_CHARACTERS)


class CreateTaskAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["create_task"]
    title: NonBlank = Field(..., min_length=1, max_length=255)
    due_in_hours: Optional[int] = Field(None, ge=0, le=MAX_TASK_DUE_HOURS)
    assignee_user_id: Optional[UUID] = None
    assign_to_owner: bool = False


class UpdateFieldAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["update_field"]
    target: Literal["contact", "lead"]
    field: Literal["lead_status", "priority", "status"]
    value: NonBlank = Field(..., min_length=1, max_length=50)


class NotifyUserAction(BaseModel):
    model_config = ConfigDict(extra="forbid")

    type: Literal["notify_user"]
    user_id: Optional[UUID] = None
    notify_owner: bool = False
    title: NonBlank = Field(..., min_length=1, max_length=255)
    body: NonBlank = Field(..., min_length=1, max_length=MAX_NOTIFICATION_CHARACTERS)


AutomationActionIn = Annotated[
    Union[SendSmsAction, SendEmailAction, CreateTaskAction, UpdateFieldAction, NotifyUserAction],
    Field(discriminator="type"),
]


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: NonBlank = Field(..., min_length=1, max_length=150)
    description: Optional[str] = Field(None, max_length=1000)
    trigger: str = Field(..., min_length=1, max_length=100)
    trigger_config: dict = Field(default_factory=dict)
    conditions: list[ConditionIn] = Field(default_factory=list, max_length=MAX_CONDITIONS)
    actions: list[AutomationActionIn] = Field(..., min_length=1, max_length=MAX_ACTIONS)
    is_active: bool = True


class AutomationUpdate(BaseModel):
    """Only the fields that are sent change. The whole rule is validated again after the change."""

    model_config = ConfigDict(extra="forbid")

    name: Optional[NonBlank] = Field(None, min_length=1, max_length=150)
    description: Optional[str] = Field(None, max_length=1000)
    trigger: Optional[str] = Field(None, min_length=1, max_length=100)
    trigger_config: Optional[dict] = None
    conditions: Optional[list[ConditionIn]] = Field(None, max_length=MAX_CONDITIONS)
    actions: Optional[list[AutomationActionIn]] = Field(None, min_length=1, max_length=MAX_ACTIONS)
    is_active: Optional[bool] = None


class AutomationResponse(BaseModel):
    id: UUID
    name: str
    description: Optional[str] = None
    trigger: str
    trigger_config: dict
    conditions: list
    actions: list
    is_active: bool
    executions: int
    last_executed: Optional[datetime] = None
    next_run_at: Optional[datetime] = None
    created_by: Optional[UUID] = None
    created_at: Optional[datetime] = None
    updated_at: Optional[datetime] = None


class AutomationListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AutomationResponse]


class RunStepResponse(BaseModel):
    index: int
    action: str
    status: str
    attempts: int
    detail: Optional[str] = None
    error: Optional[str] = None
    at: Optional[str] = None


class RunResponse(BaseModel):
    id: UUID
    automation_id: Optional[UUID] = None
    automation_name: str
    trigger: str
    status: RunStatusName
    reason: Optional[str] = None
    subject_type: Optional[str] = None
    subject_id: Optional[UUID] = None
    contact_id: Optional[UUID] = None
    attempts: int
    manual_retries: int
    last_error: Optional[str] = None
    created_at: datetime
    updated_at: datetime
    completed_at: Optional[datetime] = None


class RunDetailResponse(RunResponse):
    steps: list[RunStepResponse]


class RunListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[RunResponse]


class NotificationResponse(BaseModel):
    id: UUID
    run_id: Optional[UUID] = None
    title: str
    body: str
    read_at: Optional[datetime] = None
    created_at: datetime


class NotificationListResponse(BaseModel):
    unread: int
    items: list[NotificationResponse]


class CatalogField(BaseModel):
    field: str
    kind: str
    operators: list[str]


class CatalogTrigger(BaseModel):
    key: str
    label: str
    subject: str
    has_owner: bool
    schedule: bool
    condition_fields: list[CatalogField]
    merge_fields: list[str]


class CatalogAction(BaseModel):
    key: str
    label: str


class CatalogResponse(BaseModel):
    triggers: list[CatalogTrigger]
    actions: list[CatalogAction]
    operators: list[str]
    valueless_operators: list[str]
    schedule_frequencies: list[str]
    lead_statuses: list[str]
    priorities: list[str]
    update_fields: dict[str, dict[str, list[str]]]
    max_conditions: int
    max_actions: int
