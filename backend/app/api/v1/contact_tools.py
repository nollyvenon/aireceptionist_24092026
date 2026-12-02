"""Contact tools: archive and restore, CSV import and export, duplicate detection and the Customer 360 view.

These routes are registered before the contacts router so that the literal paths (/import,
/export.csv, /duplicates) are not read as a contact id.
"""

from collections import defaultdict
from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Activity, Appointment, Call, Company, Contact, Deal, Task, TaskStatusEnum, User
from app.schemas.crm import (
    ContactImportRequest,
    ContactImportResponse,
    DuplicateContact,
    DuplicateGroup,
    DuplicateListResponse,
    ImportRowError,
)
from app.schemas.schemas import ContactResponse
from app.security.audit import record_audit
from app.security.feature_gate import require_crm_module
from app.security.permissions import EXPORT_ROLES, WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.contact_csv import ImportFormatError, export_contacts_csv, parse_contact_csv

router = APIRouter(prefix="/contacts", tags=["Contacts"], dependencies=[Depends(require_crm_module)])

EXPORT_ROW_LIMIT = 50_000
DUPLICATE_GROUP_LIMIT = 50
TIMELINE_LIMIT = 50


async def _load_contact(db: AsyncSession, contact_id: UUID, tenant_id: UUID) -> Contact:
    result = await db.execute(select(Contact).where(Contact.id == contact_id, Contact.tenant_id == tenant_id))
    contact = result.scalar_one_or_none()
    if contact is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")
    return contact


@router.post("/{contact_id}/archive", response_model=ContactResponse)
async def archive_contact(
    contact_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Archive a contact. It keeps its history and can be restored; it is hidden from the default lists."""
    contact = await _load_contact(db, contact_id, tenant_id)
    contact.is_active = False
    await db.commit()
    await db.refresh(contact)
    return ContactResponse.model_validate(contact)


@router.post("/{contact_id}/restore", response_model=ContactResponse)
async def restore_contact(
    contact_id: UUID,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Restore an archived contact."""
    contact = await _load_contact(db, contact_id, tenant_id)
    contact.is_active = True
    await db.commit()
    await db.refresh(contact)
    return ContactResponse.model_validate(contact)


@router.get("/export.csv")
async def export_contacts(
    request: Request,
    current_user: User = Depends(require_role(*EXPORT_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Download every contact in the workspace as CSV. The download is recorded in the audit log."""
    rows = (
        await db.execute(
            select(Contact)
            .where(Contact.tenant_id == tenant_id)
            .order_by(Contact.created_at, Contact.id)
            .limit(EXPORT_ROW_LIMIT + 1)
        )
    ).scalars().all()
    if len(rows) > EXPORT_ROW_LIMIT:
        raise HTTPException(
            status_code=status.HTTP_422_UNPROCESSABLE_ENTITY,
            detail=f"This workspace has more than {EXPORT_ROW_LIMIT} contacts. Export in smaller filtered sets.",
        )
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="contacts.export",
        resource_type="contact",
        resource_id="*",
        changes={"rows": len(rows)},
    )
    await db.commit()
    return Response(
        content=export_contacts_csv(rows),
        media_type="text/csv",
        headers={"Content-Disposition": 'attachment; filename="contacts.csv"', "Cache-Control": "no-store"},
    )


@router.post("/import", response_model=ContactImportResponse)
async def import_contacts(
    data: ContactImportRequest,
    request: Request,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Import contacts from CSV text.

    dry_run defaults to true: nothing is written, and the response shows what an import would do.
    Rows with errors are listed with their line number and skipped; valid rows are still imported.
    A row whose email already exists in the workspace, or repeats an earlier row, is skipped as a duplicate.
    """
    try:
        parsed = parse_contact_csv(data.csv_text)
    except ImportFormatError as exc:
        raise HTTPException(status_code=status.HTTP_422_UNPROCESSABLE_ENTITY, detail=str(exc)) from exc

    existing_emails = {
        email.lower()
        for (email,) in (
            await db.execute(
                select(Contact.email).where(Contact.tenant_id == tenant_id, Contact.email.is_not(None))
            )
        ).all()
    }

    created = 0
    skipped = 0
    seen: set[str] = set()
    companies: dict[str, UUID] = {}
    for row in parsed.rows:
        email = row.email
        if email is not None:
            if email in existing_emails or email in seen:
                skipped += 1
                continue
            seen.add(email)
        created += 1
        if data.dry_run:
            continue

        company_id = None
        company_name = (row.values.get("company") or "").strip()
        if company_name:
            key = company_name.lower()
            if key not in companies:
                company = (
                    await db.execute(
                        select(Company).where(
                            Company.tenant_id == tenant_id,
                            func.lower(Company.name) == key,
                        )
                    )
                ).scalars().first()
                if company is None:
                    company = Company(tenant_id=tenant_id, name=company_name)
                    db.add(company)
                    await db.flush()
                companies[key] = company.id
            company_id = companies[key]

        db.add(
            Contact(
                tenant_id=tenant_id,
                company_id=company_id,
                first_name=row.values["first_name"],
                last_name=row.values.get("last_name"),
                email=email,
                phone=row.values.get("phone"),
                job_title=row.values.get("job_title"),
                lead_status=row.values.get("lead_status"),
                tags=row.tags,
                custom_fields={},
            )
        )

    if not data.dry_run:
        await record_audit(
            db,
            request=request,
            tenant_id=tenant_id,
            user_id=current_user.id,
            action="contacts.import",
            resource_type="contact",
            resource_id="*",
            changes={"created": created, "skipped_duplicates": skipped, "invalid": len(parsed.invalid)},
        )
        await db.commit()

    return ContactImportResponse(
        dry_run=data.dry_run,
        rows=parsed.total_rows,
        created=created,
        skipped_duplicates=skipped,
        invalid=[ImportRowError(line=line, message=message) for line, message in parsed.invalid],
    )


@router.get("/duplicates", response_model=DuplicateListResponse)
async def list_duplicates(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Groups of contacts that share an email address or a phone number.

    Matching is case-insensitive for email and exact after trimming for phone. Nothing is merged
    or changed here; the groups are for review.
    """
    groups: list[DuplicateGroup] = []
    for match, column, normalise in (
        ("email", func.lower(Contact.email), lambda v: v.lower()),
        ("phone", func.trim(Contact.phone), lambda v: v.strip()),
    ):
        keys = (
            await db.execute(
                select(column)
                .where(Contact.tenant_id == tenant_id, column.is_not(None), column != "")
                .group_by(column)
                .having(func.count(Contact.id) > 1)
                .order_by(column)
                .limit(DUPLICATE_GROUP_LIMIT)
            )
        ).scalars().all()
        if not keys:
            continue
        members = (
            await db.execute(
                select(Contact)
                .where(Contact.tenant_id == tenant_id, column.in_(keys))
                .order_by(Contact.created_at, Contact.id)
            )
        ).scalars().all()
        by_key: dict[str, list[Contact]] = defaultdict(list)
        for contact in members:
            raw = contact.email if match == "email" else contact.phone
            by_key[normalise(raw)].append(contact)
        for key in keys:
            groups.append(
                DuplicateGroup(
                    match=match,
                    value=key,
                    contacts=[
                        DuplicateContact(
                            id=c.id,
                            first_name=c.first_name,
                            last_name=c.last_name,
                            email=c.email,
                            phone=c.phone,
                            is_active=c.is_active,
                        )
                        for c in by_key.get(key, [])
                    ],
                )
            )
    return DuplicateListResponse(groups=groups)


@router.get("/{contact_id}/360")
async def customer_360(
    contact_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Everything the workspace knows about one contact, in one response."""
    contact = await _load_contact(db, contact_id, tenant_id)

    company = None
    if contact.company_id is not None:
        company_row = (
            await db.execute(select(Company).where(Company.id == contact.company_id, Company.tenant_id == tenant_id))
        ).scalar_one_or_none()
        if company_row is not None:
            company = {"id": str(company_row.id), "name": company_row.name, "industry": company_row.industry, "website": company_row.website}

    deals = (
        await db.execute(
            select(Deal)
            .where(Deal.tenant_id == tenant_id, Deal.contact_id == contact_id)
            .order_by(Deal.created_at.desc())
            .limit(TIMELINE_LIMIT)
        )
    ).scalars().all()
    tasks = (
        await db.execute(
            select(Task)
            .where(Task.tenant_id == tenant_id, Task.contact_id == contact_id, Task.status == TaskStatusEnum.OPEN)
            .order_by(Task.due_at.is_(None), Task.due_at)
            .limit(TIMELINE_LIMIT)
        )
    ).scalars().all()
    activities = (
        await db.execute(
            select(Activity)
            .where(Activity.tenant_id == tenant_id, Activity.contact_id == contact_id)
            .order_by(Activity.created_at.desc(), Activity.id)
            .limit(TIMELINE_LIMIT)
        )
    ).scalars().all()
    appointments = (
        await db.execute(
            select(Appointment)
            .where(Appointment.tenant_id == tenant_id, Appointment.contact_id == contact_id)
            .order_by(Appointment.start_time.desc())
            .limit(20)
        )
    ).scalars().all()
    calls = (
        await db.execute(
            select(Call)
            .where(Call.tenant_id == tenant_id, Call.contact_id == contact_id)
            .order_by(Call.started_at.desc())
            .limit(20)
        )
    ).scalars().all()

    return {
        "contact": {
            "id": str(contact.id),
            "first_name": contact.first_name,
            "last_name": contact.last_name,
            "email": contact.email,
            "phone": contact.phone,
            "job_title": contact.job_title,
            "lead_status": contact.lead_status,
            "lead_score": contact.lead_score,
            "tags": contact.tags or [],
            "custom_fields": contact.custom_fields or {},
            "is_active": contact.is_active,
            "created_at": contact.created_at.isoformat() if contact.created_at else None,
        },
        "company": company,
        "deals": [
            {
                "id": str(d.id),
                "title": d.title,
                "stage_key": d.stage_key,
                "status": d.status,
                "amount": str(d.amount) if d.amount is not None else None,
                "currency": d.currency,
            }
            for d in deals
        ],
        "open_tasks": [
            {"id": str(t.id), "title": t.title, "due_at": t.due_at.isoformat() if t.due_at else None}
            for t in tasks
        ],
        "activities": [
            {
                "id": str(a.id),
                "kind": a.kind,
                "subject": a.subject,
                "body": a.body,
                "created_at": a.created_at.isoformat() if a.created_at else None,
            }
            for a in activities
        ],
        "appointments": [
            {
                "id": str(a.id),
                "title": a.title,
                "start_time": a.start_time.isoformat(),
                "status": a.status,
            }
            for a in appointments
        ],
        "calls": [
            {
                "id": str(c.id),
                "direction": c.direction,
                "status": c.status,
                "duration_seconds": c.duration_seconds,
                "summary": c.summary,
                "started_at": c.started_at.isoformat() if c.started_at else None,
            }
            for c in calls
        ],
    }
