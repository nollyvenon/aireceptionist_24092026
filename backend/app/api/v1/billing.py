from fastapi import APIRouter, HTTPException, Header, Request, status, Depends
from pydantic import BaseModel, Field
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.config import settings
from app.database import get_db
from app.models.models import PlanPrice, RoleEnum, User, Subscription, Tenant
from app.security.audit import record_audit
from app.security.permissions import BILLING_ADMIN_ROLES, BILLING_READ_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services import stripe_billing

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

    if subscription.stripe_subscription_id:
        try:
            tenant = await db.get(Tenant, tenant_id)
            outcome = await stripe_billing.cancel_subscription(db, tenant, subscription)
        except stripe_billing.BillingError as exc:
            raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
        return {"status": outcome}

    subscription.status = "cancelled"
    await db.commit()

    return {"status": "cancelled"}


class CheckoutRequest(BaseModel):
    plan: str = Field(min_length=1, max_length=50)


class PlanPriceUpdate(BaseModel):
    amount_cents: int = Field(gt=0, le=10_000_000)
    currency: str = Field(default="USD", min_length=3, max_length=3, pattern=r"^[A-Za-z]{3}$")


def _plan_price_out(row) -> dict:
    return {"plan": row.plan, "amount_cents": row.amount_cents, "currency": row.currency}


@router.get("/plans")
async def list_plans(
    current_user: User = Depends(get_current_user),
    db: AsyncSession = Depends(get_db),
):
    """The monthly price of every paid plan an administrator has set. Any member of a workspace can read it."""
    return [_plan_price_out(row) for row in await stripe_billing.list_plan_prices(db)]


@router.put("/admin/plan-prices/{plan}")
async def set_plan_price(
    plan: str,
    data: PlanPriceUpdate,
    request: Request,
    current_user: User = Depends(require_role(RoleEnum.SUPER_ADMIN)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Set the monthly price of a paid plan. New checkouts use it; existing subscriptions keep their price."""
    if plan not in stripe_billing.PAID_PLANS:
        raise HTTPException(status_code=400, detail="Only the professional and business plans have prices")
    result = await db.execute(select(PlanPrice).where(PlanPrice.plan == plan))
    row = result.scalar_one_or_none()
    before = _plan_price_out(row) if row else None
    if row is None:
        row = PlanPrice(plan=plan)
        db.add(row)
    row.amount_cents = data.amount_cents
    row.currency = data.currency.upper()
    row.updated_by = current_user.id
    await db.flush()
    after = _plan_price_out(row)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="billing.plan_price.update",
        resource_type="plan_price",
        resource_id=plan,
        changes={"before": before, "after": after},
    )
    await db.commit()
    return after


@router.post("/checkout")
async def start_checkout(
    data: CheckoutRequest,
    current_user: User = Depends(require_role(*BILLING_ADMIN_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Buy a paid plan, or change the workspace's current Stripe subscription to it.

    A first purchase returns the Stripe Checkout URL. The plan changes only when Stripe's webhook confirms
    payment. A change to an existing Stripe subscription happens in place and returns no URL.
    """
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    try:
        url = await stripe_billing.start_checkout(
            db,
            tenant,
            data.plan,
            success_url=f"{settings.FRONTEND_URL}/dashboard/settings?checkout=success",
            cancel_url=f"{settings.FRONTEND_URL}/dashboard/settings?checkout=cancelled",
        )
    except stripe_billing.BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return {"url": url, "changed": url is None, "plan": data.plan if url is None else None}


@router.post("/portal")
async def open_billing_portal(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Stripe's billing portal for this workspace: invoices, payment methods and cancellation."""
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    try:
        url = await stripe_billing.billing_portal_url(
            db, tenant, return_url=f"{settings.FRONTEND_URL}/dashboard/settings"
        )
    except stripe_billing.BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return {"url": url}


@router.post("/stripe/webhook/{tenant_id}")
async def stripe_webhook(
    tenant_id: UUID,
    request: Request,
    stripe_signature: str = Header(default="", alias="Stripe-Signature"),
    db: AsyncSession = Depends(get_db),
):
    """Stripe's event feed for one workspace. Each request is verified with that workspace's webhook secret."""
    payload = await request.body()
    try:
        applied = await stripe_billing.handle_webhook(db, tenant_id, payload, stripe_signature)
    except stripe_billing.BillingError as exc:
        raise HTTPException(status_code=exc.status_code, detail=exc.detail) from exc
    return {"received": True, "applied": applied}
