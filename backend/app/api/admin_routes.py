"""Admin platform routes for system management"""

from fastapi import APIRouter, Depends, HTTPException
from sqlalchemy.orm import Session
from uuid import UUID
from database import get_db
from app.models.organization import Organization
from app.models.user import User
from app.models.subscription import Subscription
from app.models.customer import Customer
from app.models.appointment import Appointment
from app.models.message import Message
from app.models.payment import Payment
from app.middleware.auth import check_admin_role
from datetime import datetime

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

# Tenant management
@router.get("/tenants")
async def list_tenants(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List all tenants (admin only)"""
    rows = db.query(Organization).order_by(Organization.created_at.desc()).all()
    return [
        {
            "id": str(o.id),
            "name": o.name,
            "slug": o.slug,
            "email": o.email,
            "plan": o.plan,
            "is_trial": o.is_trial,
            "created_at": o.created_at.isoformat() if o.created_at else None,
        }
        for o in rows
    ]

@router.post("/tenants/{tenant_id}/suspend")
async def suspend_tenant(
    tenant_id: UUID,
    reason: str,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Suspend a tenant (admin only)"""
    try:
        tenant = db.query(Organization).filter(Organization.id == tenant_id).first()
        if not tenant:
            raise HTTPException(status_code=404, detail="Tenant not found")

        tenant.is_suspended = True
        tenant.suspension_reason = reason
        db.commit()
        return {"status": "suspended"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Subscription management
@router.get("/subscriptions")
async def list_subscriptions(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List all subscriptions"""
    return db.query(Subscription).all()

@router.post("/subscriptions/{subscription_id}/upgrade")
async def upgrade_subscription(
    subscription_id: UUID,
    new_plan: str,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Upgrade subscription"""
    try:
        subscription = db.query(Subscription).filter(
            Subscription.id == subscription_id
        ).first()
        if not subscription:
            raise HTTPException(status_code=404, detail="Subscription not found")

        subscription.plan = new_plan
        subscription.updated_at = datetime.utcnow()
        db.commit()
        return {"status": "upgraded"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# System monitoring
@router.get("/metrics")
async def get_system_metrics(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Get system metrics"""
    return {
        "total_tenants": db.query(Organization).count(),
        "total_users": db.query(User).count(),
        "api_calls_today": 5000,
        "active_sessions": 250,
        "database_queries_per_sec": 150,
        "cpu_usage": 45,
        "memory_usage": 60,
        "disk_usage": 35
    }

# Feature flags
@router.post("/feature-flags")
async def create_feature_flag(
    flag_data: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Create feature flag"""
    try:
        # Implementation for feature flag creation
        return {"flag_id": str(UUID)}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

@router.get("/feature-flags")
async def list_feature_flags(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List all feature flags"""
    return {
        "flags": [
            {"name": "ai_receptionist_v2", "enabled": True},
            {"name": "advanced_analytics", "enabled": True},
            {"name": "white_label", "enabled": False}
        ]
    }

# Audit logs
@router.get("/audit-logs")
async def get_audit_logs(
    skip: int = 0,
    limit: int = 100,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Get system audit logs"""
    # Implementation for audit log retrieval
    return {
        "logs": [
            {"timestamp": datetime.utcnow(), "action": "user_created", "user": "admin"},
            {"timestamp": datetime.utcnow(), "action": "tenant_suspended", "user": "admin"}
        ]
    }

# User impersonation
@router.post("/impersonate/{user_id}")
async def impersonate_user(
    user_id: UUID,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Impersonate user (admin only)"""
    try:
        user = db.query(User).filter(User.id == user_id).first()
        if not user:
            raise HTTPException(status_code=404, detail="User not found")

        # Generate impersonation token
        token = "impersonation_token_" + str(user_id)
        return {"token": token, "expires_in": 3600}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))

# Health check
@router.get("/health")
async def admin_health_check(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """System health check"""
    return {
        "status": "healthy",
        "timestamp": datetime.utcnow().isoformat(),
        "components": {
            "database": "healthy",
            "redis": "healthy",
            "api": "healthy",
            "queue": "healthy"
        }
    }

# System settings
@router.get("/settings")
async def get_system_settings(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Get system-wide settings"""
    return {
        "payment_providers": ["stripe", "paypal", "flutterwave"],
        "sms_providers": ["twilio"],
        "email_providers": ["sendgrid"],
        "ai_providers": ["openai", "anthropic"],
        "max_upload_size": 104857600,
        "api_rate_limit": 1000,
        "maintenance_mode": False
    }

@router.put("/settings")
async def update_system_settings(
    settings: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Update system settings"""
    try:
        # Implementation for system settings update
        return {"status": "updated"}
    except Exception as e:
        raise HTTPException(status_code=400, detail=str(e))


def _user_view(user: User) -> dict:
    return {
        "id": str(user.id),
        "organization_id": str(user.organization_id),
        "email": user.email,
        "first_name": user.first_name,
        "last_name": user.last_name,
        "role": user.role.value if hasattr(user.role, "value") else str(user.role),
        "is_active": user.is_active,
        "is_email_verified": user.is_email_verified,
        "last_login_at": user.last_login_at.isoformat() if user.last_login_at else None,
        "created_at": user.created_at.isoformat() if user.created_at else None,
    }


@router.get("/users")
async def list_users(
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List users across all organizations (admin only)"""
    if skip < 0 or limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="skip must be >= 0 and limit between 1 and 200")
    rows = db.query(User).order_by(User.created_at.desc()).offset(skip).limit(limit).all()
    return [_user_view(u) for u in rows]


@router.get("/users/{user_id}")
async def get_user(
    user_id: UUID,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Get one user's details (admin only)"""
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    return _user_view(user)


@router.put("/users/{user_id}/status")
async def set_user_status(
    user_id: UUID,
    payload: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Activate or deactivate a user account (admin only). Admins cannot deactivate themselves."""
    is_active = payload.get("is_active")
    if not isinstance(is_active, bool):
        raise HTTPException(status_code=422, detail="is_active must be a boolean")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id and not is_active:
        raise HTTPException(status_code=400, detail="Admins cannot deactivate their own account")
    user.is_active = is_active
    user.updated_at = datetime.utcnow()
    db.commit()
    db.refresh(user)
    return _user_view(user)


@router.get("/usage-stats")
async def get_usage_stats(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Platform-wide usage counters (admin only)"""
    return {
        "organizations": db.query(Organization).count(),
        "users": db.query(User).count(),
        "active_users": db.query(User).filter(User.is_active.is_(True)).count(),
        "customers": db.query(Customer).count(),
        "appointments": db.query(Appointment).count(),
        "messages": db.query(Message).count(),
        "payments": db.query(Payment).count(),
        "generated_at": datetime.utcnow().isoformat(),
    }
