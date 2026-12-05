"""Leads: prospects that are scored, worked and converted into contacts."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Query, status
from sqlalchemy import func, or_, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Company, Contact, Lead, LeadStatusEnum, User
from app.schemas.crm import LeadConversionResponse, LeadCreate, LeadListResponse, LeadResponse, LeadUpdate
from app.security.feature_gate import require_crm_module
from app.security.permissions import DELETE_ROLES, WRITE_ROLES
from app.security.references import ensure_reference
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.activity_log import stage_activity
from app.services.automations.catalog import LEAD_CREATED
from app.services.automations.engine import emit_event, lead_snapshot
from app.services.clock import utc_now
from app.services.lead_scoring import score_lead

router = APIRouter(prefix="/leads", tags=["Leads"], dependencies=[Depends(require_crm_module)])


def _not_found() -> HTTPException:
    return HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Lead not found")


def _to_response(lead: Lead) -> LeadResponse:
    effective = lead.score_override if lead.score_override is not None else lead.score
    return LeadResponse(
        id=lead.id,
        first_name=lead.first_name,
        last_name=lead.last_name,
        email=lead.email,
        phone=lead.phone,
        company_name=lead.company_name,
        source=lead.source,
        status=lead.status,
        owner_id=lead.owner_id,
        contact_id=lead.contact_id,
        score=lead.score,
        score_override=lead.score_override,
        effective_score=effective,
        score_factors=lead.score_factors or [],
        custom_fields=lead.custom_fields or {},
        created_at=lead.created_at,
    )


async def _load(db: AsyncSession, lead_id: UUID, tenant_id: UUID) -> Lead:
    result = await db.execute(select(Lead).where(Lead.id == lead_id, Lead.tenant_id == tenant_id))
    lead = result.scalar_one_or_none()
    if lead is None:
        raise _not_found()
    return lead


def _apply_score(lead: Lead) -> None:
    score, factors = score_lead(
        email=lead.email,
        phone=lead.phone,
        company_name=lead.company_name,
        source=lead.source,
        last_name=lead.last_name,
    )
    lead.score = score
    lead.score_factors = factors


@router.get("", response_model=LeadListResponse)
async def list_leads(
    page: int = Query(1, ge=1),
    page_size: int = Query(20, ge=1, le=100),
    status_filter: str | None = Query(None, alias="status"),
    search: str | None = Query(None, max_length=100),
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """List leads, highest effective score first."""
    filters = [Lead.tenant_id == tenant_id]
    if status_filter:
        if status_filter not in LeadStatusEnum.ALL:
            raise HTTPException(status_code=422, detail="Unknown lead status")
        filters.append(Lead.status == status_filter)
    if search:
        term = f"%{search}%"
        filters.append(or_(Lead.first_name.ilike(term), Lead.last_name.ilike(term), Lead.email.ilike(term), Lead.company_name.ilike(term)))

    total = (await db.execute(select(func.count(Lead.id)).where(*filters))).scalar() or 0
    rows = await db.execute(
        select(Lead)
        .where(*filters)
        .order_by(func.coalesce(Lead.score_override, Lead.score).desc(), Lead.created_at.desc())
        .offset((page - 1) * page_size)
        .limit(page_size)
    )
    return LeadListResponse(
        total=total,
        page=page,
        page_size=page_size,
        items=[_to_response(lead) for lead in rows.scalars().all()],
    )


@router.post("", response_model=LeadResponse, status_code=status.HTTP_201_CREATED)
async def create_lead(
    data: LeadCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Create a lead and score it from the information it holds."""
    await ensure_reference(db, User, data.owner_id, tenant_id)
    values = data.model_dump()
    lead = Lead(tenant_id=tenant_id, **values)
    _apply_score(lead)
    db.add(lead)
    await db.flush()
    # The event is staged with the lead, so a rule fires only when the lead is saved.
    await emit_event(
        db,
        tenant_id=tenant_id,
        trigger=LEAD_CREATED,
        subject_id=lead.id,
        snapshot={"lead": lead_snapshot(lead)},
        contact_id=lead.contact_id,
        owner_id=lead.owner_id,
        moment=utc_now(),
    )
    await db.commit()
    await db.refresh(lead)
    return _to_response(lead)


@router.get("/{lead_id}", response_model=LeadResponse)
async def get_lead(
    lead_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Get one lead, with the factors behind its score."""
    return _to_response(await _load(db, lead_id, tenant_id))


@router.patch("/{lead_id}", response_model=LeadResponse)
async def update_lead(
    lead_id: UUID,
    data: LeadUpdate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Change the fields that were sent and recalculate the rule score.

    Send "score_override": null to remove a manual score and return to the rule score.
    """
    lead = await _load(db, lead_id, tenant_id)
    changes = data.model_dump(exclude_unset=True)
    if "owner_id" in changes:
        await ensure_reference(db, User, changes["owner_id"], tenant_id)
    if changes.get("status") == LeadStatusEnum.CONVERTED:
        raise HTTPException(status_code=422, detail="Use the convert action to mark a lead as converted")
    if lead.status == LeadStatusEnum.CONVERTED and "status" in changes:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A converted lead keeps its status")
    for field, value in changes.items():
        setattr(lead, field, value)
    _apply_score(lead)
    await db.commit()
    await db.refresh(lead)
    return _to_response(lead)


@router.delete("/{lead_id}")
async def delete_lead(
    lead_id: UUID,
    current_user: User = Depends(require_role(*DELETE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Delete a lead. A converted lead's contact is kept."""
    lead = await _load(db, lead_id, tenant_id)
    await db.delete(lead)
    await db.commit()
    return {"status": "deleted"}


@router.post("/{lead_id}/convert", response_model=LeadConversionResponse)
async def convert_lead(
    lead_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Turn a lead into a contact.

    If a contact in the workspace already has the lead's email, the lead links to that contact
    instead of creating a duplicate. A company named on the lead is matched by name, or created.
    """
    lead = await _load(db, lead_id, tenant_id)
    if lead.status == LeadStatusEnum.CONVERTED:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="Lead is already converted")
    if lead.status == LeadStatusEnum.JUNK:
        raise HTTPException(status_code=status.HTTP_409_CONFLICT, detail="A junk lead cannot be converted")

    company_id = None
    if lead.company_name:
        company = (
            await db.execute(
                select(Company).where(
                    Company.tenant_id == tenant_id,
                    func.lower(Company.name) == lead.company_name.strip().lower(),
                )
            )
        ).scalars().first()
        if company is None:
            company = Company(tenant_id=tenant_id, name=lead.company_name.strip())
            db.add(company)
            await db.flush()
        company_id = company.id

    contact = None
    if lead.email:
        contact = (
            await db.execute(
                select(Contact).where(
                    Contact.tenant_id == tenant_id,
                    func.lower(Contact.email) == lead.email.lower(),
                )
            )
        ).scalars().first()
    if contact is None:
        contact = Contact(
            tenant_id=tenant_id,
            company_id=company_id,
            first_name=lead.first_name,
            last_name=lead.last_name,
            email=lead.email,
            phone=lead.phone,
            lead_status=LeadStatusEnum.QUALIFIED,
            source=lead.source,
            tags=[],
            custom_fields=dict(lead.custom_fields or {}),
        )
        db.add(contact)
        await db.flush()
    elif company_id is not None and contact.company_id is None:
        contact.company_id = company_id

    lead.contact_id = contact.id
    lead.status = LeadStatusEnum.CONVERTED
    stage_activity(
        db,
        tenant_id=tenant_id,
        kind="system",
        subject="Lead converted to contact",
        created_by=current_user.id,
        contact_id=contact.id,
        company_id=company_id,
    )
    await db.commit()
    await db.refresh(lead)
    return LeadConversionResponse(lead=_to_response(lead), contact_id=contact.id, company_id=company_id)
