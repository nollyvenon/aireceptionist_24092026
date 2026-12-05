"""Team members and invitations. Owners and managers invite and manage; everyone can see the team.

Rules enforced here, not in the UI:
- Nobody can change their own role or deactivate themselves.
- Managers cannot grant or change the tenant_owner role or act on owners.
- super_admin is never assignable from a tenant.
"""

from uuid import UUID

from fastapi import APIRouter, Depends, HTTPException, Request, Response, status
from pydantic import BaseModel, EmailStr, Field
from sqlalchemy import select
from sqlalchemy.ext.asyncio import AsyncSession

from app.database import get_db
from app.models.models import RoleEnum, Tenant, User
from app.schemas.schemas import UserResponse
from app.security.audit import record_audit
from app.security.permissions import INVITABLE_ROLES, MEMBER_MANAGE_ROLES
from app.security.security import get_current_tenant_id, get_current_user, require_role
from app.services import account_email
from app.services import one_time_tokens as tokens
from app.services.billing.enforcement import PlanLimitExceeded, assert_seat_available
from app.services.clock import utc_now

router = APIRouter(prefix="/users", tags=["Team"])


class InvitationCreate(BaseModel):
    email: EmailStr
    role: str


class InvitationResponse(BaseModel):
    id: UUID
    email: str
    role: str
    expires_at: str


class RoleChange(BaseModel):
    role: str = Field(min_length=1, max_length=30)


class ActiveChange(BaseModel):
    is_active: bool


def _check_grant(actor: User, role: str) -> None:
    if role not in INVITABLE_ROLES:
        raise HTTPException(status_code=422, detail="That role cannot be assigned")
    if role == RoleEnum.TENANT_OWNER and actor.role != RoleEnum.TENANT_OWNER:
        raise HTTPException(status_code=403, detail="Only an owner can grant the owner role")


async def _member(db: AsyncSession, tenant_id: UUID, user_id: UUID) -> User:
    user = (
        await db.execute(select(User).where(User.id == user_id, User.tenant_id == tenant_id))
    ).scalar_one_or_none()
    if user is None:
        raise HTTPException(status_code=404, detail="Member not found")
    return user


def _guard_target(actor: User, target: User) -> None:
    if target.id == actor.id:
        raise HTTPException(status_code=409, detail="You cannot change your own access here")
    if target.role == RoleEnum.TENANT_OWNER and actor.role != RoleEnum.TENANT_OWNER:
        raise HTTPException(status_code=403, detail="Only an owner can change an owner")


@router.get("", response_model=list[UserResponse])
async def list_members(
    _: User = Depends(get_current_user),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    result = await db.execute(select(User).where(User.tenant_id == tenant_id).order_by(User.created_at))
    return list(result.scalars().all())


@router.post("/invitations", response_model=InvitationResponse, status_code=status.HTTP_201_CREATED)
async def invite_member(
    data: InvitationCreate,
    request: Request,
    actor: User = Depends(require_role(*MEMBER_MANAGE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    _check_grant(actor, data.role)
    if await db.scalar(select(User.id).where(User.email == data.email)) is not None:
        raise HTTPException(status_code=409, detail="This email already has an account")
    try:
        await assert_seat_available(db, tenant_id, utc_now())
    except PlanLimitExceeded as exc:
        raise HTTPException(status_code=status.HTTP_402_PAYMENT_REQUIRED, detail=exc.message) from exc
    tenant = await db.get(Tenant, tenant_id)
    raw, invitation_id = await tokens.issue_token(
        db,
        purpose=tokens.PURPOSE_INVITATION,
        tenant_id=tenant_id,
        user_id=None,
        payload={"email": data.email, "role": data.role, "invited_by": str(actor.id)},
    )
    invitation = await db.get(tokens.OneTimeToken, invitation_id)
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=actor.id,
        action="user.invitation.created",
        resource_type="invitation",
        resource_id=str(invitation_id),
        changes={"role": data.role},
    )
    await db.commit()
    await account_email.send_invitation(data.email, tenant.name, raw)
    return InvitationResponse(
        id=invitation_id, email=data.email, role=data.role, expires_at=invitation.expires_at.isoformat()
    )


@router.get("/invitations", response_model=list[InvitationResponse])
async def list_invitations(
    _: User = Depends(require_role(*MEMBER_MANAGE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    rows = await tokens.pending_invitations(db, tenant_id)
    return [
        InvitationResponse(
            id=row.id,
            email=row.payload["email"],
            role=row.payload["role"],
            expires_at=row.expires_at.isoformat(),
        )
        for row in rows
    ]


@router.delete("/invitations/{invitation_id}", status_code=status.HTTP_204_NO_CONTENT)
async def revoke_invitation(
    invitation_id: UUID,
    request: Request,
    actor: User = Depends(require_role(*MEMBER_MANAGE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    if not await tokens.revoke_invitation(db, tenant_id, invitation_id):
        raise HTTPException(status_code=404, detail="Invitation not found")
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=actor.id,
        action="user.invitation.revoked",
        resource_type="invitation",
        resource_id=str(invitation_id),
        changes={},
    )
    await db.commit()
    return Response(status_code=status.HTTP_204_NO_CONTENT)


@router.patch("/{user_id}/role", response_model=UserResponse)
async def change_role(
    user_id: UUID,
    data: RoleChange,
    request: Request,
    actor: User = Depends(require_role(*MEMBER_MANAGE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    target = await _member(db, tenant_id, user_id)
    _guard_target(actor, target)
    _check_grant(actor, data.role)
    before = target.role
    target.role = data.role
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=actor.id,
        action="user.role.changed",
        resource_type="user",
        resource_id=str(target.id),
        changes={"before": before, "after": data.role},
    )
    await db.commit()
    await db.refresh(target)
    return target


@router.patch("/{user_id}/active", response_model=UserResponse)
async def change_active(
    user_id: UUID,
    data: ActiveChange,
    request: Request,
    actor: User = Depends(require_role(*MEMBER_MANAGE_ROLES)),
    tenant_id: UUID = Depends(get_current_tenant_id),
    db: AsyncSession = Depends(get_db),
):
    target = await _member(db, tenant_id, user_id)
    _guard_target(actor, target)
    target.is_active = data.is_active
    if not data.is_active:
        # Deactivating ends every session the member holds.
        target.token_version = (target.token_version or 0) + 1
    await record_audit(
        db,
        request=request,
        tenant_id=tenant_id,
        user_id=actor.id,
        action="user.active.changed",
        resource_type="user",
        resource_id=str(target.id),
        changes={"is_active": data.is_active},
    )
    await db.commit()
    await db.refresh(target)
    return target
