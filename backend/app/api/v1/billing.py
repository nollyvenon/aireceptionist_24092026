from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db
from app.models.models import User, Subscription, Tenant
from app.security.permissions import BILLING_ADMIN_ROLES, BILLING_READ_ROLES
from app.security.security import get_current_tenant_id, require_role

router = APIRouter(prefix="/billing", tags=["Billing"])


@router.get("/subscription")
async def get_subscription(
    current_user: User = Depends(require_role(*BILLING_READ_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get current subscription"""
    result = await db.execute(
        select(Subscription).where(Subscription.tenant_id == tenant_id)
    )
    subscription = result.scalar_one_or_none()

    if not subscription:
        # Get tenant to show plan
        result = await db.execute(
            select(Tenant).where(Tenant.id == tenant_id)
        )
        tenant = result.scalar_one_or_none()
        return {
            "plan": tenant.plan if tenant else "starter",
            "status": "active",
            "billing_cycle_start": None,
            "billing_cycle_end": None,
        }

    return {
        "plan": subscription.plan,
        "status": subscription.status,
        "billing_cycle_start": subscription.billing_cycle_start,
        "billing_cycle_end": subscription.billing_cycle_end,
        "amount_monthly": subscription.amount_monthly,
        "stripe_subscription_id": subscription.stripe_subscription_id,
    }


@router.post("/upgrade")
async def upgrade_plan(
    new_plan: str,
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Upgrade subscription plan"""
    valid_plans = ["starter", "professional", "business", "enterprise"]
    if new_plan not in valid_plans:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="Invalid plan"
        )

    # Update tenant plan
    result = await db.execute(
        select(Tenant).where(Tenant.id == tenant_id)
    )
    tenant = result.scalar_one_or_none()

    if not tenant:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Tenant not found"
        )

    tenant.plan = new_plan
    await db.commit()

    return {
        "status": "upgraded",
        "new_plan": new_plan,
    }


@router.get("/usage")
async def get_usage(
    current_user: User = Depends(require_role(*BILLING_READ_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get current usage metrics"""
    from datetime import datetime, timezone
    from sqlalchemy import func
    from app.models.models import Call

    # Count calls this month
    start_of_month = datetime.now(timezone.utc).replace(
        day=1, hour=0, minute=0, second=0, microsecond=0, tzinfo=None
    )

    calls_result = await db.execute(
        select(func.count(Call.id)).where(
            Call.tenant_id == tenant_id,
            Call.started_at >= start_of_month
        )
    )
    calls_this_month = calls_result.scalar() or 0

    return {
        "calls_this_month": calls_this_month,
        "calls_limit": 5000,  # Depends on plan
        "sms_sent": 0,
        "sms_limit": 1000,
        "storage_gb": 0.5,
        "storage_limit": 100,
    }


@router.post("/cancel")
async def cancel_subscription(
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Cancel subscription"""
    result = await db.execute(
        select(Subscription).where(Subscription.tenant_id == tenant_id)
    )
    subscription = result.scalar_one_or_none()

    if not subscription:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Subscription not found"
        )

    subscription.status = "cancelled"
    await db.commit()

    return {"status": "cancelled"}
