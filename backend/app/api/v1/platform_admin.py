"""Platform administration console API.

Every route requires a platform admin: an active super_admin, with two-factor authentication on when
PLATFORM_ADMIN_REQUIRE_MFA is set. Routes that change state write a platform audit row in the same transaction.
Reads are not audited.

The backup report route is the exception to user authentication. Backup jobs call it with the
BACKUP_REPORT_TOKEN bearer token. When that token is not configured the route does not exist.
"""

import re
import secrets
from datetime import datetime
from typing import Literal
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.config import settings
from app.database import get_db
from app.models.models import User
from app.schemas.platform import (
    FLAG_KEY_PATTERN,
    PLAN_CODE_PATTERN,
    BackupReport,
    BackupRunResponse,
    BackupStatusResponse,
    FeatureFlagResponse,
    FeatureFlagUpsert,
    OverrideRequest,
    PlanChangeRequest,
    PlanCreate,
    PlanResponse,
    PlanUpdate,
    PlatformAuditPage,
    PlatformAuditResponse,
    SuspendRequest,
    SystemLogPage,
    SystemLogResponse,
    TenantDetail,
    TenantPage,
    TenantSummary,
    UsageResponse,
)
from app.security.platform_access import require_platform_admin
from app.services import backups, feature_flags, platform_plans, platform_tenants
from app.services.clock import utc_now
from app.services.platform_audit import query_platform_audit
from app.services.platform_query import DEFAULT_PAGE_SIZE, MAX_PAGE_SIZE, to_naive_utc
from app.services.system_logs import query_system_logs

router = APIRouter(prefix="/platform", tags=["Platform Administration"])

MAX_OFFSET = 1_000_000
FLAG_KEY_RE = re.compile(FLAG_KEY_PATTERN)


def _check_flag_key(key: str) -> None:
    if FLAG_KEY_RE.fullmatch(key) is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="A flag key is 3 to 64 lowercase letters, digits, dots or underscores, starting with a letter",
        )


def _check_time_range(since: datetime | None, until: datetime | None) -> None:
    if since is not None and until is not None and to_naive_utc(since) >= to_naive_utc(until):
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail="since must be earlier than until")


def _tenant_detail(tenant, usage: dict, flags: dict[str, bool]) -> TenantDetail:
    summary = TenantSummary.model_validate(tenant)
    return TenantDetail(**summary.model_dump(), usage=UsageResponse(**usage), flags=flags)


async def require_backup_reporter(request: Request) -> None:
    """Backup jobs authenticate with the shared report token. Without a configured token the route does not exist."""
    expected = settings.BACKUP_REPORT_TOKEN
    if not expected:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Not found")
    header = request.headers.get("Authorization", "")
    presented = header[len("Bearer "):] if header.startswith("Bearer ") else ""
    if not secrets.compare_digest(presented.encode("utf-8"), expected.encode("utf-8")):
        raise HTTPException(
            status_code=status.HTTP_401_UNAUTHORIZED,
            detail="Could not validate credentials",
            headers={"WWW-Authenticate": "Bearer"},
        )


# ---------- Tenants ----------

@router.get("/tenants", response_model=TenantPage)
async def list_tenants(
    q: str | None = Query(default=None, max_length=100),
    status_filter: Literal["active", "suspended"] | None = Query(default=None, alias="status"),
    plan: str | None = Query(default=None, pattern=PLAN_CODE_PATTERN),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=MAX_OFFSET),
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Tenants, newest first. q matches name, slug or email."""
    search = q.strip() if q else None
    tenants, total = await platform_tenants.list_tenants(
        db,
        search=search or None,
        status_filter=status_filter,
        plan=plan,
        limit=limit,
        offset=offset,
    )
    return TenantPage(
        items=[TenantSummary.model_validate(tenant) for tenant in tenants],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/tenants/{tenant_id}", response_model=TenantDetail)
async def get_tenant(
    tenant_id: UUID,
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    tenant = await platform_tenants.get_tenant(db, tenant_id)
    usage = await platform_tenants.tenant_usage(db, tenant, utc_now())
    flags = await feature_flags.effective_flags(db, tenant.id)
    return _tenant_detail(tenant, usage, flags)


@router.post("/tenants/{tenant_id}/suspend", response_model=TenantSummary)
async def suspend_tenant(
    tenant_id: UUID,
    body: SuspendRequest,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Suspend a tenant. Its users are refused at once, including with tokens they already hold."""
    tenant = await platform_tenants.get_tenant(db, tenant_id)
    tenant = await platform_tenants.suspend_tenant(
        db, request=request, actor=admin, tenant=tenant, reason=body.reason
    )
    return TenantSummary.model_validate(tenant)


@router.post("/tenants/{tenant_id}/reactivate", response_model=TenantSummary)
async def reactivate_tenant(
    tenant_id: UUID,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    tenant = await platform_tenants.get_tenant(db, tenant_id)
    tenant = await platform_tenants.reactivate_tenant(db, request=request, actor=admin, tenant=tenant)
    return TenantSummary.model_validate(tenant)


@router.put("/tenants/{tenant_id}/plan", response_model=TenantSummary)
async def change_tenant_plan(
    tenant_id: UUID,
    body: PlanChangeRequest,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    tenant = await platform_tenants.get_tenant(db, tenant_id)
    tenant = await platform_tenants.change_tenant_plan(
        db, request=request, actor=admin, tenant=tenant, plan_code=body.plan
    )
    return TenantSummary.model_validate(tenant)


# ---------- Plans ----------

@router.get("/plans", response_model=list[PlanResponse])
async def list_plans(
    include_inactive: bool = Query(default=True),
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    plans = await platform_plans.list_plans(db, include_inactive=include_inactive)
    return [PlanResponse.model_validate(plan) for plan in plans]


@router.post("/plans", response_model=PlanResponse, status_code=status.HTTP_201_CREATED)
async def create_plan(
    body: PlanCreate,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    plan = await platform_plans.create_plan(db, request=request, actor=admin, data=body)
    return PlanResponse.model_validate(plan)


@router.patch("/plans/{code}", response_model=PlanResponse)
async def update_plan(
    code: str,
    body: PlanUpdate,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Change a plan's price, limits or availability. Send only the fields to change. Deactivate instead of deleting."""
    plan = await platform_plans.update_plan(db, request=request, actor=admin, code=code, data=body)
    return PlanResponse.model_validate(plan)


# ---------- Feature flags ----------

@router.get("/feature-flags", response_model=list[FeatureFlagResponse])
async def list_feature_flags(
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    flags = await feature_flags.list_flags(db)
    return [FeatureFlagResponse.model_validate(flag) for flag in flags]


@router.put("/feature-flags/{key}", response_model=FeatureFlagResponse)
async def upsert_feature_flag(
    key: str,
    body: FeatureFlagUpsert,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Create a flag or set its global value. A description sent on create is kept; omit it to leave the text as it is."""
    _check_flag_key(key)
    flag = await feature_flags.upsert_flag(
        db,
        request=request,
        actor=admin,
        key=key,
        is_enabled=body.is_enabled,
        description=body.description,
    )
    return FeatureFlagResponse.model_validate(flag)


@router.put("/feature-flags/{key}/tenants/{tenant_id}", response_model=FeatureFlagResponse)
async def set_feature_flag_override(
    key: str,
    tenant_id: UUID,
    body: OverrideRequest,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    _check_flag_key(key)
    flag = await feature_flags.set_override(
        db, request=request, actor=admin, key=key, tenant_id=tenant_id, is_enabled=body.is_enabled
    )
    return FeatureFlagResponse.model_validate(flag)


@router.delete("/feature-flags/{key}/tenants/{tenant_id}", response_model=FeatureFlagResponse)
async def remove_feature_flag_override(
    key: str,
    tenant_id: UUID,
    request: Request,
    admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    _check_flag_key(key)
    flag = await feature_flags.remove_override(
        db, request=request, actor=admin, key=key, tenant_id=tenant_id
    )
    return FeatureFlagResponse.model_validate(flag)


# ---------- Logs ----------

@router.get("/system-logs", response_model=SystemLogPage)
async def list_system_logs(
    level: Literal["info", "warning", "error"] | None = Query(default=None),
    component: str | None = Query(default=None, min_length=1, max_length=50),
    tenant_id: UUID | None = Query(default=None),
    q: str | None = Query(default=None, max_length=200),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=MAX_OFFSET),
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """System log entries, newest first. All filters are optional and combine. q matches the message text."""
    _check_time_range(since, until)
    rows, total = await query_system_logs(
        db,
        level=level,
        component=component,
        tenant_id=tenant_id,
        text=q.strip() if q else None,
        since=to_naive_utc(since),
        until=to_naive_utc(until),
        limit=limit,
        offset=offset,
    )
    return SystemLogPage(
        items=[SystemLogResponse.model_validate(row) for row in rows],
        total=total,
        limit=limit,
        offset=offset,
    )


@router.get("/audit-logs", response_model=PlatformAuditPage)
async def list_platform_audit(
    action: str | None = Query(default=None, max_length=100),
    tenant_id: UUID | None = Query(default=None),
    actor_user_id: UUID | None = Query(default=None),
    since: datetime | None = Query(default=None),
    until: datetime | None = Query(default=None),
    limit: int = Query(default=DEFAULT_PAGE_SIZE, ge=1, le=MAX_PAGE_SIZE),
    offset: int = Query(default=0, ge=0, le=MAX_OFFSET),
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    """Every recorded platform action, newest first."""
    _check_time_range(since, until)
    rows, total = await query_platform_audit(
        db,
        action=action,
        tenant_id=tenant_id,
        actor_user_id=actor_user_id,
        since=to_naive_utc(since),
        until=to_naive_utc(until),
        limit=limit,
        offset=offset,
    )
    items = [
        PlatformAuditResponse(
            id=row.id,
            actor_user_id=row.actor_user_id,
            actor_email=actor_email,
            action=row.action,
            target_type=row.target_type,
            target_id=row.target_id,
            tenant_id=row.tenant_id,
            changes=row.changes,
            ip_address=row.ip_address,
            user_agent=row.user_agent,
            created_at=row.created_at,
        )
        for row, actor_email in rows
    ]
    return PlatformAuditPage(items=items, total=total, limit=limit, offset=offset)


# ---------- Backups ----------

@router.get("/backups", response_model=BackupStatusResponse)
async def backup_status(
    _admin: User = Depends(require_platform_admin),
    db: AsyncSession = Depends(get_db),
):
    summary = await backups.backup_status(
        db, now=utc_now(), max_age_hours=settings.BACKUP_MAX_AGE_HOURS
    )
    return BackupStatusResponse.model_validate(summary)


@router.post(
    "/backups/report",
    response_model=BackupRunResponse,
    status_code=status.HTTP_201_CREATED,
    dependencies=[Depends(require_backup_reporter)],
)
async def report_backup_run(
    body: BackupReport,
    db: AsyncSession = Depends(get_db),
):
    """Called by backup jobs with the report token. Records one run and a system log entry for it."""
    run = await backups.record_backup_run(db, body)
    return BackupRunResponse.model_validate(run)
