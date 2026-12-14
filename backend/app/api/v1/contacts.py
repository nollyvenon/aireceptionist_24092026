from fastapi import APIRouter, HTTPException, status, Depends, Query
from sqlalchemy.ext.asyncio import AsyncSession
from sqlalchemy import select, desc, func
from uuid import UUID

from app.database import get_db
from app.services.automations import run_trigger_safely
from app.models.models import Company, Contact, User
from app.schemas.schemas import ContactResponse, ContactListResponse, ContactCreate, ContactUpdate
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_user, get_current_tenant_id, require_role

router = APIRouter(prefix="/contacts", tags=["Contacts"])


@router.get("", response_model=ContactListResponse)
async def list_contacts(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str = Query(None),
    lead_status: str = Query(None),
    archived: bool | None = Query(None, description="true: only archived contacts; false: only active; omit for both"),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List contacts"""
    filters = [Contact.tenant_id == tenant_id]

    if search:
        search_term = f"%{search}%"
        filters.append(
            (Contact.first_name.ilike(search_term)) |
            (Contact.email.ilike(search_term)) |
            (Contact.phone.ilike(search_term))
        )

    if lead_status:
        filters.append(Contact.lead_status == lead_status)

    if archived is not None:
        filters.append(Contact.is_active.is_(not archived))

    # Count and page use the same filters, so the total describes the filtered result set
    count_result = await db.execute(select(func.count(Contact.id)).where(*filters))
    total = count_result.scalar() or 0

    # Pagination
    query = select(Contact).where(*filters).order_by(desc(Contact.created_at))
    query = query.offset((page - 1) * page_size).limit(page_size)

    result = await db.execute(query)
    contacts = result.scalars().all()

    return ContactListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[ContactResponse.model_validate(contact) for contact in contacts]
    )


@router.post("", response_model=ContactResponse)
async def create_contact(
    data: ContactCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create contact"""
    await ensure_reference(db, Company, data.company_id, tenant_id)

    contact = Contact(
        tenant_id=tenant_id,
        **data.model_dump()
    )
    db.add(contact)
    await db.commit()
    await db.refresh(contact)
    await run_trigger_safely(db, tenant_id=tenant_id, trigger="contact_created", entity_id=contact.id)

    return ContactResponse.model_validate(contact)


@router.get("/{contact_id}", response_model=ContactResponse)
async def get_contact(
    contact_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get contact"""
    result = await db.execute(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.tenant_id == tenant_id
        )
    )
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact not found"
        )

    return ContactResponse.model_validate(contact)


@router.put("/{contact_id}", response_model=ContactResponse)
async def update_contact(
    contact_id: UUID,
    data: ContactUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Update contact"""
    result = await db.execute(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.tenant_id == tenant_id
        )
    )
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact not found"
        )

    changes = data.model_dump(exclude_unset=True)
    if "company_id" in changes:
        await ensure_reference(db, Company, changes["company_id"], tenant_id)
    for field, value in changes.items():
        setattr(contact, field, value)

    await db.commit()
    await db.refresh(contact)

    return ContactResponse.model_validate(contact)


@router.delete("/{contact_id}")
async def delete_contact(
    contact_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete contact"""
    result = await db.execute(
        select(Contact).where(
            Contact.id == contact_id,
            Contact.tenant_id == tenant_id
        )
    )
    contact = result.scalar_one_or_none()

    if not contact:
        raise HTTPException(
            status_code=status.HTTP_404_NOT_FOUND,
            detail="Contact not found"
        )

    await db.delete(contact)
    await db.commit()

    return {"status": "deleted"}
