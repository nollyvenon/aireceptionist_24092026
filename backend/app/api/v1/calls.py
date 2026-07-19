from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from uuid import UUID

from app.database import get_db
from app.models.models import Call, User
from app.schemas.schemas import CallResponse, CallListResponse, CallUpdate
from app.security.security import get_current_user, get_current_tenant_id

router = APIRouter(prefix="/calls", tags=["Calls"])


@router.get("", response_model=CallListResponse)
async def list_calls(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status: str = Query(None),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List calls for current tenant"""
    query = select(Call).where(Call.tenant_id == tenant_id)

    if status:
        query = query.where(Call.status == status)

    # Count total
    count_result = await db.execute(
        select(func.count(Call.id)).where(Call.tenant_id == tenant_id)
    )
    total = count_result.scalar() or 0

    # Pagination
    query = query.order_by(desc(Call.started_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    calls = result.scalars().all()

    return CallListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[CallResponse.from_orm(call) for call in calls]
    )


@router.get("/{call_id}", response_model=CallResponse)
async def get_call(
    call_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get call details"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    return CallResponse.from_orm(call)


@router.put("/{call_id}", response_model=CallResponse)
async def update_call(
    call_id: UUID,
    data: CallUpdate,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Update call"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # Update fields
    for field, value in data.dict(exclude_unset=True).items():
        setattr(call, field, value)

    await db.commit()
    await db.refresh(call)

    return CallResponse.from_orm(call)


@router.post("/{call_id}/transfer")
async def transfer_call(
    call_id: UUID,
    to_number: str,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Transfer call to another number"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    # TODO: Implement Twilio transfer logic
    call.status = "transferred"
    await db.commit()

    return {"status": "transferred", "call_id": str(call_id)}


@router.get("/{call_id}/transcript")
async def get_transcript(
    call_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get call transcript"""
    result = await db.execute(
        select(Call).where(
            Call.id == call_id,
            Call.tenant_id == tenant_id
        )
    )
    call = result.scalar_one_or_none()

    if not call:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Call not found"
        )

    return {
        "transcript": call.transcript,
        "summary": call.summary,
        "sentiment": call.sentiment,
        "confidence": call.transcript_confidence,
    }
