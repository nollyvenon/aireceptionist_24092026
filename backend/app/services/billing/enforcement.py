"""Plan limits and feature access, checked before the work they govern is done.

Each check reads the workspace's plan and its measured usage, and raises PlanLimitExceeded with a
message that is safe to show to the workspace. The routes map that to 402 Payment Required.
"""

from __future__ import annotations

from datetime import datetime
from typing import cast
from uuid import UUID

from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import Tenant
from app.services.billing import usage
from app.services.billing.plans import (
    DEFAULT_PLAN,
    FEATURE_CALL_RECORDING,
    FEATURE_CRM,
    FEATURE_KNOWLEDGE_BASE,
    FEATURE_MESSAGING,
    FEATURE_OUTBOUND_CALLS,
    PLANS,
    Plan,
    UnknownPlanError,
    get_plan,
)

FEATURE_LABELS: dict[str, str] = {
    FEATURE_OUTBOUND_CALLS: "Outbound calling",
    FEATURE_CALL_RECORDING: "Call recording",
    FEATURE_KNOWLEDGE_BASE: "The knowledge base",
    FEATURE_MESSAGING: "Messaging and campaigns",
    FEATURE_CRM: "The CRM",
}


class PlanLimitExceeded(Exception):
    """A plan limit is used up, or the plan does not include the feature. The message is for the workspace."""

    def __init__(self, message: str) -> None:
        super().__init__(message)
        self.message = message


async def effective_plan(db: AsyncSession, tenant_id: UUID) -> Plan:
    """The workspace's plan as stored on the tenant. A plan key this catalogue does not know gets the free plan's limits."""
    tenant = await db.get(Tenant, tenant_id)
    stored = cast("str | None", tenant.plan) if tenant is not None else None
    try:
        return get_plan(stored or DEFAULT_PLAN)
    except UnknownPlanError:
        return PLANS[DEFAULT_PLAN]


async def assert_call_capacity(
    db: AsyncSession, tenant_id: UUID, now: datetime
) -> Plan:
    """Refuse a new call when the plan's calls or minutes for this period are used up."""
    plan = await effective_plan(db, tenant_id)
    period = await usage.billing_period(db, tenant_id, now)
    calls, seconds = await usage.call_usage(db, tenant_id, period)
    if plan.calls_per_month is not None and calls >= plan.calls_per_month:
        raise PlanLimitExceeded(
            f"The {plan.name} plan includes {plan.calls_per_month:,} calls per month and this period's "
            "allowance is used up. Upgrade the plan to take more calls."
        )
    if plan.minutes_per_month is not None and seconds >= plan.minutes_per_month * 60:
        raise PlanLimitExceeded(
            f"The {plan.name} plan includes {plan.minutes_per_month:,} call minutes per month and this "
            "period's allowance is used up. Upgrade the plan to take more calls."
        )
    return plan


async def assert_seat_available(
    db: AsyncSession, tenant_id: UUID, now: datetime
) -> Plan:
    """Refuse a new invitation when every seat the plan includes is taken."""
    plan = await effective_plan(db, tenant_id)
    if plan.seats is None:
        return plan
    used = await usage.seats_used(db, tenant_id, now)
    if used >= plan.seats:
        raise PlanLimitExceeded(
            f"The {plan.name} plan includes {plan.seats} seats and all of them are in use. "
            "Remove a member or upgrade the plan to invite more people."
        )
    return plan


async def assert_feature(db: AsyncSession, tenant_id: UUID, feature: str) -> Plan:
    """Refuse a feature the workspace's plan does not include."""
    plan = await effective_plan(db, tenant_id)
    if not plan.has_feature(feature):
        raise PlanLimitExceeded(
            f"{FEATURE_LABELS[feature]} is not included in the {plan.name} plan. Upgrade the plan to use it."
        )
    return plan
