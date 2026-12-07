"""Tenant administration for platform admins: search, usage, suspension, reactivation and plan changes.

Suspension sets Tenant.is_active to false. Every existing check on that flag (bearer requests, login, refresh,
telephony and messaging webhooks, inbound email) then refuses the tenant. Nothing else needs to change.
"""

from datetime import datetime
from typing import Any
from uuid import UUID

from fastapi import HTTPException, Request, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy.sql.elements import ColumnElement

from app.models.models import (
    Call,
    Message,
    MessageChannelEnum,
    MessageDirectionEnum,
    PhoneNumber,
    Tenant,
    User,
)
from app.services.clock import utc_now
from app.services.platform_audit import record_platform_action
from app.services.platform_plans import get_active_plan, get_plan_by_code
from app.services.platform_query import contains_pattern
from app.services.system_logs import add_system_log

STATUS_ACTIVE = "active"
STATUS_SUSPENDED = "suspended"


async def _count(db: AsyncSession, stmt) -> int:
    return (await db.execute(stmt)).scalar_one()


async def list_tenants(
    db: AsyncSession,
    *,
    search: str | None,
    status_filter: str | None,
    plan: str | None,
    limit: int,
    offset: int,
) -> tuple[list[Tenant], int]:
    """Tenants matching the search text in name, slug or email, optionally narrowed by status and plan."""
    conditions: list[ColumnElement[bool]] = []
    if search:
        pattern = contains_pattern(search)
        conditions.append(
            or_(
                Tenant.name.ilike(pattern, escape="\\"),
                Tenant.slug.ilike(pattern, escape="\\"),
                Tenant.email.ilike(pattern, escape="\\"),
            )
        )
    if status_filter == STATUS_ACTIVE:
        conditions.append(Tenant.is_active.is_(True))
    elif status_filter == STATUS_SUSPENDED:
        conditions.append(Tenant.is_active.is_(False))
    if plan:
        conditions.append(Tenant.plan == plan)

    count_stmt = select(func.count()).select_from(Tenant)
    page_stmt = select(Tenant)
    for condition in conditions:
        count_stmt = count_stmt.where(condition)
        page_stmt = page_stmt.where(condition)

    total = await _count(db, count_stmt)
    rows = (
        await db.execute(
            page_stmt.order_by(Tenant.created_at.desc(), Tenant.id).limit(limit).offset(offset)
        )
    ).scalars().all()
    return list(rows), total


async def get_tenant(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Tenant not found")
    return tenant


async def tenant_usage(db: AsyncSession, tenant: Tenant, now: datetime) -> dict[str, Any]:
    """Usage this calendar month (UTC), measured against the tenant's plan limits when the plan is known."""
    period_start = now.replace(day=1, hour=0, minute=0, second=0, microsecond=0)
    calls = await _count(
        db,
        select(func.count(Call.id)).where(Call.tenant_id == tenant.id, Call.started_at >= period_start),
    )
    sms = await _count(
        db,
        select(func.count(Message.id)).where(
            Message.tenant_id == tenant.id,
            Message.channel == MessageChannelEnum.SMS,
            Message.direction == MessageDirectionEnum.OUTBOUND,
            Message.created_at >= period_start,
        ),
    )
    seats = await _count(
        db,
        select(func.count(User.id)).where(User.tenant_id == tenant.id, User.is_active.is_(True)),
    )
    numbers = await _count(db, select(func.count(PhoneNumber.id)).where(PhoneNumber.tenant_id == tenant.id))
    plan = await get_plan_by_code(db, tenant.plan)
    return {
        "period_start": period_start,
        "calls_this_month": calls,
        "calls_limit": plan.calls_per_month if plan else None,
        "sms_sent_this_month": sms,
        "sms_limit": plan.sms_per_month if plan else None,
        "active_seats": seats,
        "seat_limit": plan.max_seats if plan else None,
        "phone_numbers": numbers,
    }


async def suspend_tenant(
    db: AsyncSession, *, request: Request, actor: User, tenant: Tenant, reason: str
) -> Tenant:
    if tenant.id == actor.tenant_id:
        raise HTTPException(
            status_code=status.HTTP_409_CONFLICT,
            detail="You cannot suspend the workspace you administer the platform from",
        )
    if not tenant.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tenant is already suspended")

    tenant.is_active = False
    tenant.suspended_at = utc_now()
    tenant.suspension_reason = reason
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="tenant.suspended",
        target_type="tenant",
        target_id=str(tenant.id),
        tenant_id=tenant.id,
        changes={"is_active": {"from": True, "to": False}, "reason": reason},
    )
    add_system_log(
        db,
        level="warning",
        component="tenant.lifecycle",
        message="Tenant suspended by a platform administrator",
        tenant_id=tenant.id,
        details={"actor_user_id": str(actor.id)},
    )
    await db.commit()
    return tenant


async def reactivate_tenant(db: AsyncSession, *, request: Request, actor: User, tenant: Tenant) -> Tenant:
    if tenant.is_active:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tenant is not suspended")

    previous_reason = tenant.suspension_reason
    tenant.is_active = True
    tenant.suspended_at = None
    tenant.suspension_reason = None
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="tenant.reactivated",
        target_type="tenant",
        target_id=str(tenant.id),
        tenant_id=tenant.id,
        changes={"is_active": {"from": False, "to": True}, "cleared_reason": previous_reason},
    )
    add_system_log(
        db,
        level="info",
        component="tenant.lifecycle",
        message="Tenant reactivated by a platform administrator",
        tenant_id=tenant.id,
        details={"actor_user_id": str(actor.id)},
    )
    await db.commit()
    return tenant


async def change_tenant_plan(
    db: AsyncSession, *, request: Request, actor: User, tenant: Tenant, plan_code: str
) -> Tenant:
    plan = await get_active_plan(db, plan_code)
    if plan is None:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail="That plan does not exist or is no longer offered",
        )
    if tenant.plan == plan_code:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Tenant is already on this plan")

    previous = tenant.plan
    tenant.plan = plan_code
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="tenant.plan_changed",
        target_type="tenant",
        target_id=str(tenant.id),
        tenant_id=tenant.id,
        changes={"plan": {"from": previous, "to": plan_code}},
    )
    await db.commit()
    return tenant
