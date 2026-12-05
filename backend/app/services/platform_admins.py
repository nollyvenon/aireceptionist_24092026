"""Granting and revoking platform admin access. Only the operator CLI calls these; no HTTP route does.

Each change writes a platform audit row with no actor, because the operator running the CLI is not a user.
Revoking bumps the user's session version, so tokens the user already holds stop working.
"""

from sqlalchemy import func, select
from sqlalchemy.ext.asyncio import AsyncSession

from app.models.models import RoleEnum, User
from app.security.permissions import INVITABLE_ROLES
from app.services.platform_audit import record_platform_action


class PlatformAdminError(Exception):
    """A grant or revoke that cannot proceed. The message is safe to show to the operator."""


async def _user_by_email(db: AsyncSession, email: str) -> User:
    users = (
        await db.execute(select(User).where(func.lower(User.email) == email.strip().lower()))
    ).scalars().all()
    if not users:
        raise PlatformAdminError(f"No user has the email {email}")
    if len(users) > 1:
        raise PlatformAdminError(f"More than one user has the email {email}; resolve the duplicate first")
    return users[0]


async def grant_platform_admin(db: AsyncSession, *, email: str) -> tuple[User, bool]:
    """Make an existing user a platform admin. Returns the user and whether the role changed."""
    user = await _user_by_email(db, email)
    if user.role == RoleEnum.SUPER_ADMIN:
        return user, False

    previous = user.role
    user.role = RoleEnum.SUPER_ADMIN
    record_platform_action(
        db,
        request=None,
        actor_user_id=None,
        action="platform_admin.granted",
        target_type="user",
        target_id=str(user.id),
        tenant_id=user.tenant_id,
        changes={"role": {"from": previous, "to": RoleEnum.SUPER_ADMIN}},
    )
    await db.commit()
    return user, True


async def revoke_platform_admin(db: AsyncSession, *, email: str, role: str) -> User:
    """Remove platform admin access and set the user to an ordinary tenant role. Ends their sessions."""
    if role not in INVITABLE_ROLES:
        raise PlatformAdminError(f"{role} is not a role a tenant member can hold")
    user = await _user_by_email(db, email)
    if user.role != RoleEnum.SUPER_ADMIN:
        raise PlatformAdminError(f"{email} is not a platform admin")

    user.role = role
    user.token_version = (user.token_version or 0) + 1
    record_platform_action(
        db,
        request=None,
        actor_user_id=None,
        action="platform_admin.revoked",
        target_type="user",
        target_id=str(user.id),
        tenant_id=user.tenant_id,
        changes={
            "role": {"from": RoleEnum.SUPER_ADMIN, "to": role},
            "sessions_ended": True,
        },
    )
    await db.commit()
    return user
