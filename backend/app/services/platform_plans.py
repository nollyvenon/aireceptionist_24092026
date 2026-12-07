"""Plan catalogue. Plans are created and edited by platform admins and deactivated rather than deleted,
so a tenant that is on a plan always has a row to read its limits from."""

from typing import Any
from uuid import uuid4

from fastapi import HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Plan, User
from app.schemas.platform import PlanCreate, PlanUpdate
from app.services.clock import utc_now
from app.services.platform_audit import changed_fields, record_platform_action


def _plan_values(plan: Plan) -> dict[str, Any]:
    return {
        "name": plan.name,
        "monthly_price_cents": plan.monthly_price_cents,
        "currency": plan.currency,
        "calls_per_month": plan.calls_per_month,
        "sms_per_month": plan.sms_per_month,
        "max_seats": plan.max_seats,
        "sort_order": plan.sort_order,
        "is_active": plan.is_active,
    }


async def get_plan_by_code(db: AsyncSession, code: str) -> Plan | None:
    """The plan with this code, active or not."""
    return (await db.execute(select(Plan).where(Plan.code == code))).scalar_one_or_none()


async def get_active_plan(db: AsyncSession, code: str) -> Plan | None:
    """The plan with this code only when it is still offered."""
    return (
        await db.execute(select(Plan).where(Plan.code == code, Plan.is_active.is_(True)))
    ).scalar_one_or_none()


async def list_plans(db: AsyncSession, *, include_inactive: bool) -> list[Plan]:
    stmt = select(Plan).order_by(Plan.sort_order, Plan.code)
    if not include_inactive:
        stmt = stmt.where(Plan.is_active.is_(True))
    return list((await db.execute(stmt)).scalars().all())


async def _require_plan(db: AsyncSession, code: str) -> Plan:
    plan = await get_plan_by_code(db, code)
    if plan is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Plan not found")
    return plan


async def create_plan(db: AsyncSession, *, request: Request, actor: User, data: PlanCreate) -> Plan:
    if await get_plan_by_code(db, data.code) is not None:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A plan with this code already exists")

    now = utc_now()
    plan = Plan(
        id=uuid4(),
        code=data.code,
        name=data.name,
        monthly_price_cents=data.monthly_price_cents,
        currency=data.currency,
        calls_per_month=data.calls_per_month,
        sms_per_month=data.sms_per_month,
        max_seats=data.max_seats,
        sort_order=data.sort_order,
        is_active=True,
        created_at=now,
        updated_at=now,
    )
    db.add(plan)
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="plan.created",
        target_type="plan",
        target_id=data.code,
        changes={"created": _plan_values(plan)},
    )
    await db.commit()
    return plan


async def update_plan(db: AsyncSession, *, request: Request, actor: User, code: str, data: PlanUpdate) -> Plan:
    plan = await _require_plan(db, code)
    before = _plan_values(plan)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(plan, field, value)
    plan.updated_at = utc_now()
    changes = changed_fields(before, _plan_values(plan))
    record_platform_action(
        db,
        request=request,
        actor_user_id=actor.id,
        action="plan.updated",
        target_type="plan",
        target_id=code,
        changes=changes,
    )
    await db.commit()
    return plan
