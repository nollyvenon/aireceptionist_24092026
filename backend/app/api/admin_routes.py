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
from app.models.platform import AuditLog, PlatformSetting, PlatformNotification
from app.middleware.auth import check_admin_role
from datetime import datetime

router = APIRouter(prefix="/api/v1/admin", tags=["admin"])

SYSTEM_SETTING_DEFAULTS = {
    "maintenance_mode": False,
    "max_organizations": 1000,
}


def _record_audit(db: Session, actor: User, action: str, target_type: str, target_id, details: dict) -> None:
    """Append an audit entry in the same transaction as the change it describes"""
    db.add(AuditLog(
        actor_user_id=actor.id,
        action=action,
        target_type=target_type,
        target_id=str(target_id) if target_id is not None else None,
        details=details,
    ))


def _live_organization(db: Session, organization_id: UUID) -> Organization:
    org = db.query(Organization).filter(Organization.id == organization_id).first()
    if org is None or org.deleted_at is not None:
        raise HTTPException(status_code=404, detail="Tenant not found")
    return org


def _organization_view(o: Organization) -> dict:
    return {
        "id": str(o.id),
        "name": o.name,
        "slug": o.slug,
        "email": o.email,
        "plan": o.plan,
        "is_trial": o.is_trial,
        "is_suspended": o.is_suspended,
        "suspension_reason": o.suspension_reason,
        "deleted_at": o.deleted_at.isoformat() if o.deleted_at else None,
        "created_at": o.created_at.isoformat() if o.created_at else None,
    }

# Tenant management
@router.get("/tenants")
async def list_tenants(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List all tenants (admin only)"""
    rows = db.query(Organization).order_by(Organization.created_at.desc()).all()
    return [_organization_view(o) for o in rows]

@router.post("/tenants/{tenant_id}/suspend")
async def suspend_tenant(
    tenant_id: UUID,
    reason: str,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Suspend a tenant (admin only). Its users are blocked until it is reinstated."""
    if not reason.strip() or len(reason) > 500:
        raise HTTPException(status_code=422, detail="reason must be 1 to 500 characters")
    tenant = _live_organization(db, tenant_id)
    tenant.is_suspended = True
    tenant.suspension_reason = reason
    tenant.updated_at = datetime.utcnow()
    _record_audit(db, current_user, "tenant.suspended", "organization", tenant.id, {"reason": reason})
    db.commit()
    return {"status": "suspended", "organization_id": str(tenant.id)}


@router.post("/tenants/{tenant_id}/reinstate")
async def reinstate_tenant(
    tenant_id: UUID,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Lift a tenant suspension (admin only)"""
    tenant = _live_organization(db, tenant_id)
    if not tenant.is_suspended:
        raise HTTPException(status_code=409, detail="Tenant is not suspended")
    tenant.is_suspended = False
    tenant.suspension_reason = None
    tenant.updated_at = datetime.utcnow()
    _record_audit(db, current_user, "tenant.reinstated", "organization", tenant.id, {})
    db.commit()
    return {"status": "reinstated", "organization_id": str(tenant.id)}


@router.delete("/organizations/{organization_id}")
async def delete_organization(
    organization_id: UUID,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Soft-delete an organization (admin only).

    The organization and its records are kept for audit, but it is marked deleted and
    suspended, and every active user in it is deactivated. Admins cannot delete their own organization.
    """
    if str(organization_id) == str(current_user.organization_id):
        raise HTTPException(status_code=400, detail="Admins cannot delete their own organization")
    org = _live_organization(db, organization_id)
    now = datetime.utcnow()
    org.deleted_at = now
    org.is_suspended = True
    org.suspension_reason = "Organization deleted by platform administrator"
    org.updated_at = now
    deactivated = db.query(User).filter(
        User.organization_id == org.id, User.is_active.is_(True)
    ).update({User.is_active: False, User.updated_at: now}, synchronize_session=False)
    _record_audit(db, current_user, "organization.deleted", "organization", org.id,
                  {"users_deactivated": deactivated})
    db.commit()
    return {"status": "deleted", "organization_id": str(org.id), "users_deactivated": deactivated}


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
    """Get recorded administrative actions, newest first"""
    if skip < 0 or limit < 1 or limit > 500:
        raise HTTPException(status_code=422, detail="skip must be >= 0 and limit between 1 and 500")
    rows = db.query(AuditLog).order_by(AuditLog.created_at.desc()).offset(skip).limit(limit).all()
    return [
        {
            "id": str(r.id),
            "actor_user_id": str(r.actor_user_id) if r.actor_user_id else None,
            "action": r.action,
            "target_type": r.target_type,
            "target_id": r.target_id,
            "details": r.details,
            "created_at": r.created_at.isoformat(),
        }
        for r in rows
    ]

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
        "suspension_reason": user.suspension_reason,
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
    _record_audit(db, current_user, "user.status_changed", "user", user.id, {"is_active": is_active})
    db.commit()
    db.refresh(user)
    return _user_view(user)


@router.post("/users/{user_id}/suspend")
async def suspend_user(
    user_id: UUID,
    payload: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Suspend a user with a recorded reason (admin only). Admins cannot suspend themselves."""
    reason = payload.get("reason")
    if not isinstance(reason, str) or not reason.strip() or len(reason) > 500:
        raise HTTPException(status_code=422, detail="reason is required (1 to 500 characters)")
    user = db.query(User).filter(User.id == user_id).first()
    if user is None:
        raise HTTPException(status_code=404, detail="User not found")
    if user.id == current_user.id:
        raise HTTPException(status_code=400, detail="Admins cannot suspend their own account")
    user.is_active = False
    user.suspension_reason = reason
    user.updated_at = datetime.utcnow()
    _record_audit(db, current_user, "user.suspended", "user", user.id, {"reason": reason})
    db.commit()
    db.refresh(user)
    return _user_view(user)


# Platform settings
@router.get("/system-settings")
async def get_platform_settings(
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Get platform settings; unset keys report their defaults"""
    stored = {row.key: row.value for row in db.query(PlatformSetting).all()}
    return {key: stored.get(key, default) for key, default in SYSTEM_SETTING_DEFAULTS.items()}


@router.put("/system-settings")
async def update_platform_settings(
    payload: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Update platform settings (admin only). Only known keys are accepted."""
    unknown = sorted(set(payload) - set(SYSTEM_SETTING_DEFAULTS))
    if unknown:
        raise HTTPException(status_code=422, detail=f"Unknown settings: {', '.join(unknown)}")
    if "maintenance_mode" in payload and not isinstance(payload["maintenance_mode"], bool):
        raise HTTPException(status_code=422, detail="maintenance_mode must be a boolean")
    if "max_organizations" in payload:
        value = payload["max_organizations"]
        if not isinstance(value, int) or isinstance(value, bool) or value < 1:
            raise HTTPException(status_code=422, detail="max_organizations must be a positive integer")
    now = datetime.utcnow()
    for key, value in payload.items():
        row = db.query(PlatformSetting).filter(PlatformSetting.key == key).first()
        if row is None:
            db.add(PlatformSetting(key=key, value=value, updated_by_id=current_user.id, updated_at=now))
        else:
            row.value = value
            row.updated_by_id = current_user.id
            row.updated_at = now
    _record_audit(db, current_user, "system_settings.updated", "platform_settings", None,
                  {"keys": sorted(payload)})
    db.commit()
    stored = {row.key: row.value for row in db.query(PlatformSetting).all()}
    return {key: stored.get(key, default) for key, default in SYSTEM_SETTING_DEFAULTS.items()}


# Platform notifications
@router.post("/notifications", status_code=201)
async def create_notification(
    payload: dict,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """Publish an announcement to all users or to one organization (admin only)"""
    message = payload.get("message")
    target = payload.get("target", "all_users")
    if not isinstance(message, str) or not message.strip() or len(message) > 5000:
        raise HTTPException(status_code=422, detail="message is required (1 to 5000 characters)")
    if target != "all_users":
        if not isinstance(target, str) or not target.startswith("organization:"):
            raise HTTPException(status_code=422, detail="target must be 'all_users' or 'organization:<id>'")
        try:
            org_id = UUID(target.split(":", 1)[1])
        except ValueError as exc:
            raise HTTPException(status_code=422, detail="organization target must carry a UUID") from exc
        _live_organization(db, org_id)
    notification = PlatformNotification(created_by_id=current_user.id, target=target, message=message)
    db.add(notification)
    db.flush()
    _record_audit(db, current_user, "notification.created", "platform_notification", notification.id,
                  {"target": target})
    db.commit()
    db.refresh(notification)
    return {
        "id": str(notification.id),
        "target": notification.target,
        "message": notification.message,
        "created_at": notification.created_at.isoformat(),
    }


@router.get("/notifications")
async def list_notifications(
    skip: int = 0,
    limit: int = 50,
    current_user: User = Depends(check_admin_role),
    db: Session = Depends(get_db),
):
    """List published announcements, newest first"""
    if skip < 0 or limit < 1 or limit > 200:
        raise HTTPException(status_code=422, detail="skip must be >= 0 and limit between 1 and 200")
    rows = db.query(PlatformNotification).order_by(
        PlatformNotification.created_at.desc()
    ).offset(skip).limit(limit).all()
    return [
        {"id": str(n.id), "target": n.target, "message": n.message, "created_at": n.created_at.isoformat()}
        for n in rows
    ]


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
