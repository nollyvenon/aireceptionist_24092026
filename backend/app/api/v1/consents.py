"""Contact consent: the current decision per channel and the append-only history behind it."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Contact, User
from app.schemas.voice import ConsentCreate, ConsentResponse, ConsentStateResponse
from app.security.audit import record_audit
from app.security.permissions import WRITE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.consent import CHANNELS, consent_history, current_consent, record_consent

router = APIRouter(prefix="/contacts", tags=["Consent"])


async def _contact_in_tenant(db: AsyncSession, tenant_id: UUID, contact_id: UUID) -> None:
    found = (
        await db.execute(select(Contact.id).where(Contact.id == contact_id, Contact.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if found is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Contact not found")


@router.get("/{contact_id}/consent", response_model=ConsentStateResponse)
async def get_contact_consent(
    contact_id: UUID,
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The latest decision for each channel, and the full history behind it."""
    await _contact_in_tenant(db, tenant_id, contact_id)
    current = {
        channel: await current_consent(db, tenant_id, contact_id, channel) for channel in CHANNELS
    }
    history = await consent_history(db, tenant_id, contact_id)
    return ConsentStateResponse(
        current=current,
        history=[ConsentResponse.model_validate(row) for row in history],
    )


@router.post(
    "/{contact_id}/consent",
    response_model=ConsentResponse,
    status_code=status.HTTP_201_CREATED,
)
async def record_contact_consent(
    request: Request,
    contact_id: UUID,
    data: ConsentCreate,
    current_user: User = Depends(require_role(*WRITE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Record a consent decision. Decisions are appended, never edited, and each one is audited."""
    await _contact_in_tenant(db, tenant_id, contact_id)
    row = await record_consent(
        db,
        tenant_id=tenant_id,
        contact_id=contact_id,
        channel=data.channel,
        status=data.status,
        source=data.source,
        evidence=data.evidence,
        recorded_by_user_id=current_user.id,
    )
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="contact.consent.record",
        resource_type="contact",
        resource_id=str(contact_id),
        changes={"channel": data.channel, "status": data.status, "source": data.source},
    )
    await db.commit()
    return ConsentResponse.model_validate(row)
