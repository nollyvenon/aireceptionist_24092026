from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, func
from uuid import UUID

from app.database import get_db
from app.models.models import Appointment, Contact, User
from app.schemas.schemas import AppointmentResponse, AppointmentListResponse, AppointmentCreate, AppointmentUpdate
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_user, get_current_tenant_id, require_role
from app.services.integrations.catalog import EVENT_APPOINTMENT_CREATED
from app.services.integrations.hooks import (
    record_appointment_change,
    record_appointment_removed,
    record_appointment_updated,
)

router = APIRouter(prefix="/appointments", tags=["Appointments"])


@router.get("", response_model=AppointmentListResponse)
async def list_appointments(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List appointments"""
    filters = [Appointment.tenant_id == tenant_id]

    if status:
        filters.append(Appointment.status == status)

    # Count and page use the same filters, so the total describes the filtered result set
    count_result = await db.execute(select(func.count(Appointment.id)).where(*filters))
    total = count_result.scalar() or 0

    query = select(Appointment).where(*filters).order_by(Appointment.start_time)
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    appointments = result.scalars().all()

    return AppointmentListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[AppointmentResponse.model_validate(apt) for apt in appointments]
    )


@router.post("", response_model=AppointmentResponse)
async def create_appointment(
    data: AppointmentCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create appointment"""
    await ensure_reference(db, Contact, data.contact_id, tenant_id)

    appointment = Appointment(
        tenant_id=tenant_id,
        **data.model_dump()
    )
    db.add(appointment)
    await record_appointment_change(
        db, tenant_id=tenant_id, appointment=appointment, event_type=EVENT_APPOINTMENT_CREATED
    )
    await db.commit()
    await db.refresh(appointment)

    return AppointmentResponse.model_validate(appointment)


@router.get("/{appointment_id}", response_model=AppointmentResponse)
async def get_appointment(
    appointment_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get appointment"""
    result = await db.execute(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.tenant_id == tenant_id
        )
    )
    appointment = result.scalar_one_or_none()

    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found"
        )

    return AppointmentResponse.model_validate(appointment)


@router.put("/{appointment_id}", response_model=AppointmentResponse)
async def update_appointment(
    appointment_id: UUID,
    data: AppointmentUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Update appointment"""
    result = await db.execute(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.tenant_id == tenant_id
        )
    )
    appointment = result.scalar_one_or_none()

    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found"
        )

    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(appointment, field, value)

    await record_appointment_updated(db, tenant_id=tenant_id, appointment=appointment)
    await db.commit()
    await db.refresh(appointment)

    return AppointmentResponse.model_validate(appointment)


@router.delete("/{appointment_id}")
async def delete_appointment(
    appointment_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete appointment"""
    result = await db.execute(
        select(Appointment).where(
            Appointment.id == appointment_id,
            Appointment.tenant_id == tenant_id
        )
    )
    appointment = result.scalar_one_or_none()

    if not appointment:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Appointment not found"
        )

    await record_appointment_removed(db, tenant_id=tenant_id, appointment=appointment)
    await db.delete(appointment)
    await db.commit()

    return {"status": "deleted"}
