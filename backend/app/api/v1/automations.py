"""Automations: workspace workflows that run a fixed action when a fixed trigger fires.

Reads are open to every member of the tenant. Creating, editing and switching automations on or off
needs a write role. Deleting one needs a delete role. Every write is audited in the same transaction.
Run history is read-only: runs are written by the automation service, never by a request.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from pydantic import BaseModel, ConfigDict, Field, field_validator, model_validator
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.automation_run import AutomationRun, AutomationRunStatusEnum
from app.models.models import Automation, User
from app.security.audit import record_audit
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.automations import ACTION_TYPES, TRIGGERS, validate_action

router = APIRouter(prefix="/automations", tags=["Automations"])

DUPLICATE_NAME = "An automation with this name already exists"
TRIGGER_NAMES = tuple(TRIGGERS)


def _clean_name(value: str) -> str:
    cleaned = value.strip()
    if not cleaned:
        raise ValueError("Name cannot be blank")
    return cleaned


class AutomationCreate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str = Field(min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    trigger: str
    action_type: str
    action_params: dict[str, Any] = Field(default_factory=dict)

    @field_validator("name")
    @classmethod
    def _name(cls, value: str) -> str:
        return _clean_name(value)

    @field_validator("trigger")
    @classmethod
    def _known_trigger(cls, value: str) -> str:
        if value not in TRIGGERS:
            raise ValueError(f"Trigger must be one of: {', '.join(TRIGGER_NAMES)}")
        return value

    @model_validator(mode="after")
    def _known_action(self) -> "AutomationCreate":
        if self.action_type not in ACTION_TYPES:
            raise ValueError(f"Action must be one of: {', '.join(ACTION_TYPES)}")
        self.action_params = validate_action(self.action_type, self.action_params)
        return self


class AutomationUpdate(BaseModel):
    model_config = ConfigDict(extra="forbid")

    name: str | None = Field(default=None, min_length=1, max_length=255)
    description: str | None = Field(default=None, max_length=2000)
    trigger: str | None = None
    action_type: str | None = None
    action_params: dict[str, Any] | None = None

    @field_validator("name")
    @classmethod
    def _name(cls, value: str | None) -> str | None:
        return None if value is None else _clean_name(value)

    @field_validator("trigger")
    @classmethod
    def _known_trigger(cls, value: str | None) -> str | None:
        if value is not None and value not in TRIGGERS:
            raise ValueError(f"Trigger must be one of: {', '.join(TRIGGER_NAMES)}")
        return value

    @field_validator("action_type")
    @classmethod
    def _known_action_type(cls, value: str | None) -> str | None:
        if value is not None and value not in ACTION_TYPES:
            raise ValueError(f"Action must be one of: {', '.join(ACTION_TYPES)}")
        return value


class AutomationResponse(BaseModel):
    id: UUID
    name: str
    description: str | None
    trigger: str
    action_type: str
    action_params: dict[str, Any]
    is_active: bool
    executions: int
    last_executed: datetime | None
    created_at: datetime | None
    updated_at: datetime | None

    @classmethod
    def from_model(cls, automation: Automation) -> "AutomationResponse":
        action = automation.actions or {}
        return cls(
            id=automation.id,
            name=automation.name,
            description=automation.description,
            trigger=automation.trigger,
            action_type=action.get("type", ""),
            action_params=action.get("params") or {},
            is_active=bool(automation.is_active),
            executions=automation.executions or 0,
            last_executed=automation.last_executed,
            created_at=automation.created_at,
            updated_at=automation.updated_at,
        )


class AutomationListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AutomationResponse]


class AutomationRunResponse(BaseModel):
    id: UUID
    automation_id: UUID
    trigger: str
    entity_type: str
    entity_id: UUID
    status: str
    error: str | None
    result: dict[str, Any]
    started_at: datetime | None
    finished_at: datetime | None


class AutomationRunListResponse(BaseModel):
    total: int
    page: int
    page_size: int
    items: list[AutomationRunResponse]


async def _load(db: AsyncSession, tenant_id: UUID, automation_id: UUID) -> Automation:
    automation = (
        await db.execute(
            select(Automation).where(Automation.id == automation_id, Automation.tenant_id == tenant_id)
        )
    ).scalar_one_or_none()
    if automation is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Automation not found")
    return automation


async def _name_taken(db: AsyncSession, tenant_id: UUID, name: str, exclude_id: UUID | None = None) -> bool:
    query = select(Automation.id).where(Automation.tenant_id == tenant_id, Automation.name == name)
    if exclude_id is not None:
        query = query.where(Automation.id != exclude_id)
    return (await db.execute(query)).first() is not None


def _audit_changes(automation: Automation, extra: dict) -> dict:
    return {"name": automation.name, "trigger": automation.trigger, **extra}


async def _audit(
    db: AsyncSession,
    request: Request,
    tenant_id: UUID,
    user_id: UUID,
    action: str,
    automation: Automation,
    changes: dict,
) -> None:
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        resource_type="automation",
        resource_id=str(automation.id),
        changes=_audit_changes(automation, changes),
    )


@router.get("", response_model=AutomationListResponse)
async def list_automations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_active: bool | None = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    filters = [Automation.tenant_id == tenant_id]
    if is_active is not None:
        filters.append(Automation.is_active.is_(is_active))
    total = (await db.execute(select(func.count(Automation.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(Automation)
            .where(*filters)
            .order_by(Automation.name, Automation.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return AutomationListResponse(
        total=int(total),
        page=page,
        page_size=page_size,
        items=[AutomationResponse.from_model(row) for row in rows],
    )


@router.post("", response_model=AutomationResponse, status_code=status.HTTP_201_CREATED)
async def create_automation(
    request: Request,
    data: AutomationCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    if await _name_taken(db, tenant_id, data.name):
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_NAME)
    automation = Automation(
        tenant_id=tenant_id,
        name=data.name,
        description=data.description,
        trigger=data.trigger,
        trigger_config={},
        conditions={},
        actions={"type": data.action_type, "params": data.action_params},
        is_active=True,
        is_tested=False,
        executions=0,
    )
    db.add(automation)
    await db.flush()
    await _audit(db, request, tenant_id, current_user.id, "automation.create", automation,
                 {"action_type": data.action_type})
    await db.commit()
    await db.refresh(automation)
    return AutomationResponse.from_model(automation)


@router.get("/{automation_id}", response_model=AutomationResponse)
async def get_automation(
    automation_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    return AutomationResponse.from_model(await _load(db, tenant_id, automation_id))


@router.patch("/{automation_id}", response_model=AutomationResponse)
async def update_automation(
    automation_id: UUID,
    request: Request,
    data: AutomationUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    automation = await _load(db, tenant_id, automation_id)
    sent = data.model_fields_set
    current_action = automation.actions or {}
    action_type = data.action_type if "action_type" in sent and data.action_type is not None else current_action.get("type")
    if "action_params" in sent and data.action_params is not None:
        raw_params = data.action_params
    elif "action_type" in sent and data.action_type is not None and data.action_type != current_action.get("type"):
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="Action parameters are required when the action type changes",
        )
    else:
        raw_params = current_action.get("params") or {}
    try:
        params = validate_action(action_type, raw_params)
    except ValueError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    if "name" in sent and data.name is not None:
        if await _name_taken(db, tenant_id, data.name, exclude_id=automation.id):
            raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail=DUPLICATE_NAME)
        automation.name = data.name
    if "description" in sent:
        automation.description = data.description
    if "trigger" in sent and data.trigger is not None:
        automation.trigger = data.trigger
    automation.actions = {"type": action_type, "params": params}
    await _audit(db, request, tenant_id, current_user.id, "automation.update", automation,
                 {"fields": sorted(sent)})
    await db.commit()
    await db.refresh(automation)
    return AutomationResponse.from_model(automation)


@router.post("/{automation_id}/enable", response_model=AutomationResponse)
async def enable_automation(
    automation_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    automation = await _load(db, tenant_id, automation_id)
    automation.is_active = True
    await _audit(db, request, tenant_id, current_user.id, "automation.enable", automation, {})
    await db.commit()
    await db.refresh(automation)
    return AutomationResponse.from_model(automation)


@router.post("/{automation_id}/disable", response_model=AutomationResponse)
async def disable_automation(
    automation_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    automation = await _load(db, tenant_id, automation_id)
    automation.is_active = False
    await _audit(db, request, tenant_id, current_user.id, "automation.disable", automation, {})
    await db.commit()
    await db.refresh(automation)
    return AutomationResponse.from_model(automation)


@router.delete("/{automation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def delete_automation(
    automation_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    automation = await _load(db, tenant_id, automation_id)
    changes = _audit_changes(automation, {})
    resource_id = str(automation.id)
    await db.delete(automation)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="automation.delete",
        resource_type="automation",
        resource_id=resource_id,
        changes=changes,
    )
    await db.commit()
    return None


@router.get("/{automation_id}/runs", response_model=AutomationRunListResponse)
async def list_automation_runs(
    automation_id: UUID,
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    run_status: str | None = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    await _load(db, tenant_id, automation_id)
    if run_status is not None and run_status not in (AutomationRunStatusEnum.SUCCESS, AutomationRunStatusEnum.FAILED):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="Unknown run status")
    filters = [AutomationRun.tenant_id == tenant_id, AutomationRun.automation_id == automation_id]
    if run_status is not None:
        filters.append(AutomationRun.status == run_status)
    total = (await db.execute(select(func.count(AutomationRun.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(AutomationRun)
            .where(*filters)
            .order_by(AutomationRun.started_at.desc(), AutomationRun.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    items = [
        AutomationRunResponse(
            id=row.id,
            automation_id=row.automation_id,
            trigger=row.trigger,
            entity_type=row.entity_type,
            entity_id=row.entity_id,
            status=row.status,
            error=row.error,
            result=row.result or {},
            started_at=row.started_at,
            finished_at=row.finished_at,
        )
        for row in rows
    ]
    return AutomationRunListResponse(total=int(total), page=page, page_size=page_size, items=items)
