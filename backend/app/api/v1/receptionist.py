"""Receptionist settings: business hours, recording retention, capacity and the spoken messages."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Tenant, User
from app.schemas.receptionist import ReceptionistSettings
from app.security.audit import record_audit
from app.security.permissions import CONFIG_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services.call_lifecycle import receptionist_settings

router = APIRouter(prefix="/receptionist", tags=["Receptionist"])


async def _tenant(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return tenant


@router.get("/settings", response_model=ReceptionistSettings)
async def get_receptionist_settings(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's receptionist settings. Defaults apply until they are saved."""
    return receptionist_settings(await _tenant(db, tenant_id))


@router.put("/settings", response_model=ReceptionistSettings)
async def update_receptionist_settings(
    request: Request,
    data: ReceptionistSettings,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Replace the receptionist settings. The change is audited with the values before and after."""
    tenant = await _tenant(db, tenant_id)
    before = receptionist_settings(tenant).model_dump(mode="json")
    after = data.model_dump(mode="json")
    tenant.settings = {**(tenant.settings or {}), "receptionist": after}
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="receptionist.settings.update",
        resource_type="tenant",
        resource_id=str(tenant_id),
        changes={"before": before, "after": after},
    )
    await db.commit()
    return data
