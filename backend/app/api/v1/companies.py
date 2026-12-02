"""Companies: the organisations that contacts, leads, deals and tasks belong to."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import delete, func, select, update
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Company, Contact, User
from app.schemas.crm import CompanyCreate, CompanyListResponse, CompanyResponse, CompanyUpdate
from app.security.feature_gate import require_crm_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role

router = APIRouter(prefix="/companies", tags=["Companies"], dependencies=[Depends(require_crm_module)])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Company not found")


async def _load(db: AsyncSession, company_id: UUID, tenant_id: UUID) -> Company:
    result = await db.execute(select(Company).where(Company.id == company_id, Company.tenant_id == tenant_id))
    company = result.scalar_one_or_none()
    if company is None:
        raise _not_found()
    return company


@router.get("", response_model=CompanyListResponse)
async def list_companies(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    search: str | None = Query(None, max_length=100),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List companies in the caller's workspace, optionally filtered by name."""
    filters = [Company.tenant_id == tenant_id, Company.is_active.is_(True)]
    if search:
        filters.append(Company.name.ilike(f"%{search}%"))

    total = (await db.execute(select(func.count(Company.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Company).where(*filters).order_by(Company.name).offset((page - 1) * page_size).limit(page_size)
    )
    return CompanyListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[CompanyResponse.model_validate(c) for c in rows.scalars().all()],
    )


@router.post("", response_model=CompanyResponse, status_code=status.HTTP_201_CREATED)
async def create_company(
    data: CompanyCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a company."""
    company = Company(tenant_id=tenant_id, **data.model_dump())
    db.add(company)
    await db.commit()
    await db.refresh(company)
    return CompanyResponse.model_validate(company)


@router.get("/{company_id}", response_model=CompanyResponse)
async def get_company(
    company_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one company in the caller's workspace."""
    return CompanyResponse.model_validate(await _load(db, company_id, tenant_id))


@router.patch("/{company_id}", response_model=CompanyResponse)
async def update_company(
    company_id: UUID,
    data: CompanyUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the fields that were sent. Omitted fields keep their stored value."""
    company = await _load(db, company_id, tenant_id)
    for field, value in data.model_dump(exclude_unset=True).items():
        setattr(company, field, value)
    await db.commit()
    await db.refresh(company)
    return CompanyResponse.model_validate(company)


@router.delete("/{company_id}")
async def delete_company(
    company_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a company. Its contacts stay, detached from the company. Deals, tasks and activities keep their history with the link cleared."""
    await _load(db, company_id, tenant_id)
    # Contacts are detached explicitly: the ORM relationship would otherwise cascade-delete them.
    await db.execute(
        update(Contact)
        .where(Contact.company_id == company_id, Contact.tenant_id == tenant_id)
        .values(company_id=None)
    )
    await db.execute(delete(Company).where(Company.id == company_id, Company.tenant_id == tenant_id))
    await db.commit()
    return {"status": "deleted"}
