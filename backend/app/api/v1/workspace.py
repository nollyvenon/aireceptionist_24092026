"""Workspace profile: read by every member, changed by owners and managers. Changes are audited."""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, status
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import Tenant, User
from app.schemas.workspace import WorkspaceProfile, WorkspaceUpdate
from app.security.audit import record_audit
from app.security.permissions import CONFIG_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role

router = APIRouter(prefix="/workspace", tags=["Workspace"])


async def _tenant(db: AsyncSession, tenant_id: UUID) -> Tenant:
    tenant = await db.get(Tenant, tenant_id)
    if tenant is None:
        raise HTTPException(status_code=status.HTTP_404_NOT_FOUND, detail="Workspace not found")
    return tenant


def _profile(tenant: Tenant) -> WorkspaceProfile:
    return WorkspaceProfile(
        name=tenant.name,
        email=tenant.email,
        phone=tenant.phone,
        timezone=tenant.timezone or "UTC",
    )


@router.get("", response_model=WorkspaceProfile)
async def get_workspace(
    current_user: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """The workspace's company details."""
    return _profile(await _tenant(db, tenant_id))


@router.patch("", response_model=WorkspaceProfile)
async def update_workspace(
    request: Request,
    data: WorkspaceUpdate,
    current_user: User = Depends(require_role(*CONFIG_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    """Replace the company details. The workspace email must not belong to another workspace."""
    tenant = await _tenant(db, tenant_id)
    taken = await db.execute(
        select(Tenant.id).where(Tenant.email == data.email, Tenant.id != tenant_id)
    )
    if taken.first() is not None:
        raise HTTPException(
            status_code=status.HTTP_400_BAD_REQUEST,
            detail="That email is already used by another workspace",
        )

    before = _profile(tenant).model_dump(mode="json")
    tenant.name = data.name
    tenant.email = data.email
    tenant.phone = data.phone
    tenant.timezone = data.timezone
    after = _profile(tenant).model_dump(mode="json")

    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=current_user.id,
        action="workspace.update",
        resource_type="tenant",
        resource_id=str(tenant_id),
        changes={"before": before, "after": after},
    )
    await db.commit()
    return _profile(tenant)
