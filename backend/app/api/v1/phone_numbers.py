from fastapi import APIRouter, HTTPException, status, Depends
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select
from uuid import UUID

from app.database import get_db
from app.models.models import AIAgent, PhoneNumber, User
from app.schemas.schemas import PhoneNumberResponse, PhoneNumberCreate
from app.security.permissions import CONFIG_ROLES, DELETE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_user, get_current_tenant_id, require_role

router = APIRouter(prefix="/phone-numbers", tags=["Phone Numbers"])


@router.get("")
async def list_phone_numbers(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List phone numbers"""
    result = await db.execute(
        select(PhoneNumber).where(PhoneNumber.tenant_id == tenant_id)
    )
    phone_numbers = result.scalars().all()

    return {
        "items": [PhoneNumberResponse.model_validate(pn) for pn in phone_numbers]
    }


@router.post("", response_model=PhoneNumberResponse)
async def create_phone_number(
    data: PhoneNumberCreate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create phone number"""
    await ensure_reference(db, AIAgent, data.ai_agent_id, tenant_id)

    phone_number = PhoneNumber(
        tenant_id=tenant_id,
        **data.model_dump()
    )
    db.add(phone_number)
    await db.commit()
    await db.refresh(phone_number)

    return PhoneNumberResponse.model_validate(phone_number)


@router.get("/{phone_number_id}", response_model=PhoneNumberResponse)
async def get_phone_number(
    phone_number_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get phone number"""
    result = await db.execute(
        select(PhoneNumber).where(
            PhoneNumber.id == phone_number_id,
            PhoneNumber.tenant_id == tenant_id
        )
    )
    phone_number = result.scalar_one_or_none()

    if not phone_number:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Phone number not found"
        )

    return PhoneNumberResponse.model_validate(phone_number)


@router.delete("/{phone_number_id}")
async def delete_phone_number(
    phone_number_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete phone number"""
    result = await db.execute(
        select(PhoneNumber).where(
            PhoneNumber.id == phone_number_id,
            PhoneNumber.tenant_id == tenant_id
        )
    )
    phone_number = result.scalar_one_or_none()

    if not phone_number:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Phone number not found"
        )

    await db.delete(phone_number)
    await db.commit()

    return {"status": "deleted"}
