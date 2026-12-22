"""Activity API routes"""

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy.orm import Session
from uuid import UUID
from typing import Optional

from database import get_db
from app.middleware.auth import get_current_user
from app.models.activity import Activity

router = APIRouter(prefix="/api/v1/activities", tags=["activities"])


def _activity_view(activity: Activity) -> dict:
    return {
        "id": str(activity.id),
        "organization_id": str(activity.organization_id),
        "customer_id": str(activity.customer_id) if activity.customer_id else None,
        "appointment_id": str(activity.appointment_id) if activity.appointment_id else None,
        "activity_type": (
            activity.activity_type.value if hasattr(activity.activity_type, "value") else str(activity.activity_type)
        ),
        "title": activity.title,
        "description": activity.description,
        "created_at": activity.created_at.isoformat() if activity.created_at else None,
    }

@router.get("")
async def list_activities(
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    customer_id: Optional[UUID] = Query(None),
    activity_type: Optional[str] = Query(None),
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """List activities"""
    query = db.query(Activity).filter(Activity.organization_id == user.organization_id)

    if customer_id:
        query = query.filter(Activity.customer_id == customer_id)

    if activity_type:
        query = query.filter(Activity.activity_type == activity_type)

    total = query.count()
    activities = query.order_by(Activity.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "items": [_activity_view(a) for a in activities],
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/{activity_id}")
async def get_activity(
    activity_id: UUID,
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get activity by ID"""
    activity = db.query(Activity).filter(
        Activity.id == activity_id,
        Activity.organization_id == user.organization_id
    ).first()

    if not activity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    return _activity_view(activity)

@router.get("/customer/{customer_id}")
async def get_customer_activities(
    customer_id: UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get activities for a customer"""
    query = db.query(Activity).filter(
        Activity.organization_id == user.organization_id,
        Activity.customer_id == customer_id
    )

    total = query.count()
    activities = query.order_by(Activity.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "customer_id": str(customer_id),
        "items": [_activity_view(a) for a in activities],
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.get("/appointment/{appointment_id}")
async def get_appointment_activities(
    appointment_id: UUID,
    skip: int = Query(0, ge=0),
    limit: int = Query(50, ge=1, le=100),
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Get activities recorded against one appointment"""
    query = db.query(Activity).filter(
        Activity.organization_id == user.organization_id,
        Activity.appointment_id == appointment_id
    )

    total = query.count()
    activities = query.order_by(Activity.created_at.desc()).offset(skip).limit(limit).all()

    return {
        "appointment_id": str(appointment_id),
        "items": [_activity_view(a) for a in activities],
        "total": total,
        "skip": skip,
        "limit": limit
    }

@router.delete("/{activity_id}")
async def delete_activity(
    activity_id: UUID,
    user = Depends(get_current_user),
    db: Session = Depends(get_db)
):
    """Delete activity"""
    activity = db.query(Activity).filter(
        Activity.id == activity_id,
        Activity.organization_id == user.organization_id
    ).first()

    if not activity:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")

    db.delete(activity)
    db.commit()
    return {"message": "Activity deleted successfully"}
