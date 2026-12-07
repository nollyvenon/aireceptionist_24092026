"""Workflow automation: rules that fire on events and schedules, the run log, retries and notifications.

Literal paths (/catalog, /runs, /notifications) are declared before /{automation_id} so they are not
read as ids. Rules are changed by owners and managers, because a rule can send messages to contacts.
Every member can read the rules and the run log of their workspace.
"""

from uuid import UUID, uuid4

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import (
    Automation,
    AutomationRun,
    AutomationRunStatusEnum,
    User,
    UserNotification,
)
from app.schemas.automations import (
    AutomationCreate,
    AutomationListResponse,
    AutomationResponse,
    AutomationUpdate,
    CatalogAction,
    CatalogField,
    CatalogResponse,
    CatalogTrigger,
    NotificationListResponse,
    NotificationResponse,
    RunDetailResponse,
    RunListResponse,
    RunResponse,
    RunStepResponse,
)
from app.security.audit import record_audit
from app.security.feature_gate import require_automations_module
from app.security.permissions import CONFIG_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.automations import catalog
from app.services.automations.engine import requeue_run
from app.services.automations.rules import RuleValidationError, validate_for_tenant
from app.services.automations.scheduler import first_slot
from app.services.clock import utc_now

router = APIRouter(
    prefix="/automations",
    tags=["Automations"],
    dependencies=[Depends(require_automations_module)],
)


def _not_found(detail: str) -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail=detail)


def _validation(exc: RuleValidationError) -> HTTPException:
    return HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=exc.errors)


async def _load_rule(db: AsyncSession, tenant_id: UUID, automation_id: UUID) -> Automation:
    result = await db.execute(select(Automation).where(Automation.id == automation_id, Automation.tenant_id == tenant_id))
    rule = result.scalar_one_or_none()
    if rule is None:
        raise _not_found("Automation not found")
    return rule


async def _load_run(db: AsyncSession, tenant_id: UUID, run_id: UUID) -> AutomationRun:
    result = await db.execute(select(AutomationRun).where(AutomationRun.id == run_id, AutomationRun.tenant_id == tenant_id))
    run = result.scalar_one_or_none()
    if run is None:
        raise _not_found("Automation run not found")
    return run


def _rule_response(rule: Automation) -> AutomationResponse:
    return AutomationResponse(
        id=rule.id,
        name=rule.name,
        description=rule.description,
        trigger=rule.trigger,
        trigger_config=rule.trigger_config or {},
        conditions=rule.conditions or [],
        actions=rule.actions or [],
        is_active=bool(rule.is_active),
        executions=rule.executions or 0,
        last_executed=rule.last_executed,
        next_run_at=rule.next_run_at,
        created_by=rule.created_by,
        created_at=rule.created_at,
        updated_at=rule.updated_at,
    )


def _run_response(run: AutomationRun) -> RunResponse:
    return RunResponse(
        id=run.id,
        automation_id=run.automation_id,
        automation_name=run.automation_name,
        trigger=run.trigger,
        status=run.status,
        reason=run.reason,
        subject_type=run.subject_type,
        subject_id=run.subject_id,
        contact_id=run.contact_id,
        attempts=run.attempts or 0,
        manual_retries=run.manual_retries or 0,
        last_error=run.last_error,
        created_at=run.created_at,
        updated_at=run.updated_at,
        completed_at=run.completed_at,
    )


def _run_detail(run: AutomationRun) -> RunDetailResponse:
    steps = [RunStepResponse(**{key: step.get(key) for key in RunStepResponse.model_fields}) for step in run.steps or []]
    return RunDetailResponse(**_run_response(run).model_dump(), steps=steps)


def _definition_args(data: AutomationCreate) -> dict:
    return {
        "trigger": data.trigger,
        "trigger_config": data.trigger_config,
        "conditions": [condition.model_dump() for condition in data.conditions],
        "actions": [action.model_dump() for action in data.actions],
    }


async def _audit(db, request, tenant_id, user_id, action: str, resource_id: str, changes: dict) -> None:
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=user_id,
        action=action,
        resource_type="automation",
        resource_id=resource_id,
        changes=changes,
    )


@router.get("/catalog", response_model=CatalogResponse)
async def automation_catalog(current_user: User = Depends(get_current_user)):
    """What a rule may use: triggers and their fields, merge fields, actions, operators and values."""
    triggers = [
        CatalogTrigger(
            key=spec.key,
            label=spec.label,
            subject=spec.subject,
            has_owner=spec.has_owner,
            schedule=spec.schedule,
            condition_fields=[
                CatalogField(field=f"{spec.subject}.{name}", kind=kind, operators=list(catalog.OPERATORS_BY_KIND[kind]))
                for name, kind in spec.condition_fields.items()
            ],
            merge_fields=list(spec.merge_fields),
        )
        for spec in catalog.TRIGGERS.values()
    ]
    return CatalogResponse(
        triggers=triggers,
        actions=[CatalogAction(key=spec.key, label=spec.label) for spec in catalog.ACTIONS.values()],
        operators=list(catalog.OPERATORS),
        valueless_operators=list(catalog.VALUELESS_OPERATORS),
        schedule_frequencies=list(catalog.SCHEDULE_FREQUENCIES),
        lead_statuses=list(catalog.LEAD_STATUS_VALUES),
        priorities=list(catalog.PRIORITY_VALUES),
        update_fields={target: {field: list(values) for field, values in fields.items()} for target, fields in catalog.UPDATABLE_FIELDS.items()},
        max_conditions=10,
        max_actions=10,
    )


@router.get("/runs", response_model=RunListResponse)
async def list_runs(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    automation_id: UUID | None = Query(None),
    status_filter: str | None = Query(None, alias="status"),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The run log, newest first. Filter by rule or by status."""
    filters = [AutomationRun.tenant_id == tenant_id]
    if automation_id is not None:
        filters.append(AutomationRun.automation_id == automation_id)
    if status_filter is not None:
        if status_filter not in AutomationRunStatusEnum.ALL:
            raise HTTPException(status_code=422, detail="Unknown run status")
        filters.append(AutomationRun.status == status_filter)
    total = (await db.execute(select(func.count(AutomationRun.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(AutomationRun)
            .where(*filters)
            .order_by(AutomationRun.created_at.desc(), AutomationRun.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return RunListResponse(
        total=int(total),
        page=page,
        page_size=page_size,
        items=[_run_response(run) for run in rows],
    )


@router.get("/runs/{run_id}", response_model=RunDetailResponse)
async def get_run(
    run_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    return _run_detail(await _load_run(db, tenant_id, run_id))


@router.post("/runs/{run_id}/retry", response_model=RunDetailResponse)
async def retry_run(
    run_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Queue a failed run again. Steps that succeeded are not repeated."""
    run = await _load_run(db, tenant_id, run_id)
    if run.status != AutomationRunStatusEnum.FAILED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Only a failed run can be retried")
    if run.automation_id is None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="The rule was deleted, so this run cannot be retried")
    rule = await db.get(Automation, run.automation_id)
    if rule is None or not rule.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Enable the rule before retrying its runs")
    await requeue_run(db, run)
    await _audit(db, request, tenant_id, current_user.id, "automation.run_retry", str(run.id), {"automation_id": str(rule.id)})
    await db.commit()
    await db.refresh(run)
    return _run_detail(run)


@router.get("/notifications", response_model=NotificationListResponse)
async def my_notifications(
    limit: int = Query(50, ge=1, le=200),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The current user's notifications, unread first, then newest first."""
    mine = [UserNotification.tenant_id == tenant_id, UserNotification.user_id == current_user.id]
    unread = (
        await db.execute(select(func.count(UserNotification.id)).where(*mine, UserNotification.read_at.is_(None)))
    ).scalar() or 0
    rows = (
        await db.execute(
            select(UserNotification)
            .where(*mine)
            .order_by(UserNotification.read_at.is_(None).desc(), UserNotification.created_at.desc(), UserNotification.id)
            .limit(limit)
        )
    ).scalars().all()
    return NotificationListResponse(
        unread=int(unread),
        items=[
            NotificationResponse(
                id=row.id,
                run_id=row.run_id,
                title=row.title,
                body=row.body,
                read_at=row.read_at,
                created_at=row.created_at,
            )
            for row in rows
        ],
    )


@router.post("/notifications/{notification_id}/read", response_model=NotificationResponse)
async def mark_notification_read(
    notification_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    row = (
        await db.execute(
            select(UserNotification).where(
                UserNotification.id == notification_id,
                UserNotification.tenant_id == tenant_id,
                UserNotification.user_id == current_user.id,
            )
        )
    ).scalar_one_or_none()
    if row is None:
        raise _not_found("Notification not found")
    if row.read_at is None:
        row.read_at = utc_now()
        await db.commit()
    return NotificationResponse(
        id=row.id,
        run_id=row.run_id,
        title=row.title,
        body=row.body,
        read_at=row.read_at,
        created_at=row.created_at,
    )


@router.get("", response_model=AutomationListResponse)
async def list_automations(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    is_active: bool | None = Query(None),
    trigger: str | None = Query(None, max_length=100),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    filters = [Automation.tenant_id == tenant_id]
    if is_active is not None:
        filters.append(Automation.is_active.is_(is_active))
    if trigger is not None:
        filters.append(Automation.trigger == trigger)
    total = (await db.execute(select(func.count(Automation.id)).where(*filters))).scalar() or 0
    rows = (
        await db.execute(
            select(Automation)
            .where(*filters)
            .order_by(Automation.created_at.desc(), Automation.id)
            .offset((page - 1) * page_size)
            .limit(page_size)
        )
    ).scalars().all()
    return AutomationListResponse(
        total=int(total),
        page=page,
        page_size=page_size,
        items=[_rule_response(rule) for rule in rows],
    )


@router.post("", response_model=AutomationResponse, status_code=status.HTTP_201_CREATED)
async def create_automation(
    request: Request,
    data: AutomationCreate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    try:
        definition = await validate_for_tenant(db, tenant_id, **_definition_args(data))
    except RuleValidationError as exc:
        raise _validation(exc) from exc
    now = utc_now()
    schedule_next = (
        await first_slot(db, tenant_id, definition.trigger_config, now)
        if catalog.TRIGGERS[definition.trigger].schedule and data.is_active
        else None
    )
    rule = Automation(
        id=uuid4(),
        tenant_id=tenant_id,
        created_by=current_user.id,
        name=data.name,
        description=data.description,
        trigger=definition.trigger,
        trigger_config=definition.trigger_config,
        conditions=definition.conditions,
        actions=definition.actions,
        is_active=data.is_active,
        is_tested=False,
        executions=0,
        next_run_at=schedule_next,
        created_at=now,
        updated_at=now,
    )
    db.add(rule)
    await _audit(
        db, request, tenant_id, current_user.id, "automation.create", str(rule.id),
        {"trigger": definition.trigger, "actions": len(definition.actions), "is_active": data.is_active},
    )
    await db.commit()
    return _rule_response(rule)


@router.get("/{automation_id}", response_model=AutomationResponse)
async def get_automation(
    automation_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    return _rule_response(await _load_rule(db, tenant_id, automation_id))


@router.patch("/{automation_id}", response_model=AutomationResponse)
async def update_automation(
    automation_id: UUID,
    request: Request,
    data: AutomationUpdate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    rule = await _load_rule(db, tenant_id, automation_id)
    sent = data.model_fields_set
    for key in ("name", "trigger", "actions", "is_active"):
        if key in sent and getattr(data, key) is None:
            raise HTTPException(status_code=422, detail=f"{key} cannot be empty")

    merged_trigger = data.trigger if "trigger" in sent else rule.trigger
    merged_config = (data.trigger_config or {}) if "trigger_config" in sent else (rule.trigger_config or {})
    merged_conditions = (
        [condition.model_dump() for condition in data.conditions or []]
        if "conditions" in sent
        else list(rule.conditions or [])
    )
    merged_actions = (
        [action.model_dump() for action in data.actions]
        if "actions" in sent
        else list(rule.actions or [])
    )
    try:
        definition = await validate_for_tenant(
            db,
            tenant_id,
            trigger=merged_trigger,
            trigger_config=merged_config,
            conditions=merged_conditions,
            actions=merged_actions,
        )
    except RuleValidationError as exc:
        raise _validation(exc) from exc

    if "name" in sent:
        rule.name = data.name
    if "description" in sent:
        rule.description = data.description
    if "is_active" in sent:
        rule.is_active = data.is_active
    rule.trigger = definition.trigger
    rule.trigger_config = definition.trigger_config
    rule.conditions = definition.conditions
    rule.actions = definition.actions
    now = utc_now()
    if catalog.TRIGGERS[definition.trigger].schedule and rule.is_active:
        if rule.next_run_at is None or {"trigger", "trigger_config", "is_active"} & sent:
            rule.next_run_at = await first_slot(db, tenant_id, definition.trigger_config, now)
    else:
        rule.next_run_at = None
    rule.updated_at = now
    await _audit(db, request, tenant_id, current_user.id, "automation.update", str(rule.id), {"fields": sorted(sent)})
    await db.commit()
    return _rule_response(rule)


@router.delete("/{automation_id}")
async def delete_automation(
    automation_id: UUID,
    request: Request,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a rule. Its run history stays in the log, under the rule's name at the time."""
    rule = await _load_rule(db, tenant_id, automation_id)
    await _audit(db, request, tenant_id, current_user.id, "automation.delete", str(rule.id), {"trigger": rule.trigger})
    await db.delete(rule)
    await db.commit()
    return {"status": "deleted"}
