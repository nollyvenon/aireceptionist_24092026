"""Timeline entries: notes and logged calls, emails and meetings, plus system events."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Activity, Company, Contact, Deal, User
from app.schemas.crm import ActivityCreate, ActivityListResponse, ActivityResponse
from app.security.feature_gate import require_crm_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.activity_log import stage_activity

router = APIRouter(prefix="/activities", tags=["Activities"], dependencies=[Depends(require_crm_module)])


@router.get("", response_model=ActivityListResponse)
async def list_activities(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    contact_id: UUID | None = Query(None),
    company_id: UUID | None = Query(None),
    deal_id: UUID | None = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List timeline entries, newest first, optionally for one contact, company or deal."""
    filters = [Activity.tenant_id == tenant_id]
    if contact_id:
        filters.append(Activity.contact_id == contact_id)
    if company_id:
        filters.append(Activity.company_id == company_id)
    if deal_id:
        filters.append(Activity.deal_id == deal_id)

    total = (await db.execute(select(func.count(Activity.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Activity)
        .where(*filters)
        .order_by(Activity.created_at.desc(), Activity.id)
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return ActivityListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[ActivityResponse.model_validate(a) for a in rows.scalars().all()],
    )


@router.post("", response_model=ActivityResponse, status_code=status.HTTP_201_CREATED)
async def create_activity(
    data: ActivityCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Record a note, call, email or meeting on the timeline."""
    await ensure_reference(db, Contact, data.contact_id, tenant_id)
    await ensure_reference(db, Company, data.company_id, tenant_id)
    await ensure_reference(db, Deal, data.deal_id, tenant_id)
    activity = stage_activity(
        db,
        tenant_id=tenant_id,
        kind=data.kind,
        subject=data.subject.strip() if data.subject else None,
        body=data.body,
        created_by=current_user.id,
        contact_id=data.contact_id,
        company_id=data.company_id,
        deal_id=data.deal_id,
    )
    await db.commit()
    await db.refresh(activity)
    return ActivityResponse.model_validate(activity)


@router.delete("/{activity_id}")
async def delete_activity(
    activity_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a manually recorded entry. System events are kept as the audit of what happened to a record."""
    result = await db.execute(select(Activity).where(Activity.id == activity_id, Activity.tenant_id == tenant_id))
    activity = result.scalar_one_or_none()
    if activity is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Activity not found")
    if activity.kind == "system":
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="System events cannot be deleted")
    await db.delete(activity)
    await db.commit()
    return {"status": "deleted"}
