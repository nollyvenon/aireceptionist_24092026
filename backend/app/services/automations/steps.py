"""The types a step and its run share. Kept apart from the executors so the engine can import them
without importing the messaging stack, which imports the call lifecycle that imports the engine."""

from __future__ import annotations

from collections.abc import Mapping
from dataclasses import dataclass
from datetime import datetime
from typing import Any
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession  # noqa: F401 - re-exported for typing in executors

from app.models.models import AutomationRun, Contact


class RetryableStepError(Exception):
    """A step failed in a way a later attempt may fix. The run waits out the job's backoff and tries again."""


@dataclass(frozen=True)
class StepContext:
    tenant_id: UUID
    run: AutomationRun
    contact: Contact | None
    owner_id: UUID | None
    merge: Mapping[str, Mapping[str, Any] | None]
    moment: datetime


@dataclass(frozen=True)
class StepOutcome:
    status: str
    detail: str
