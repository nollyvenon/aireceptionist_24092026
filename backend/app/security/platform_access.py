"""Platform administration access.

Platform admins hold the super_admin role. The role is never assignable from a tenant (see users.py and
permissions.py), so a tenant owner cannot make themselves a platform admin. Admins are created and removed only
by the operator CLI (app/cli.py), which writes a platform audit row each time.

A platform admin must also have two-factor authentication enabled, unless the operator sets
PLATFORM_ADMIN_REQUIRE_MFA to false.
"""

from fastapi import Depends, HTTPException, status

from app.config import settings
from app.models.models import RoleEnum, User
from app.security.security import get_current_user


async def require_platform_admin(current_user: User = Depends(get_current_user)) -> User:
    """Authenticated, active, super_admin, and (when required) with two-factor authentication on."""
    if current_user.role != RoleEnum.SUPER_ADMIN:
        raise HTTPException(status_code=status.HTTP_403_FORBIDDEN, detail="Not enough permissions")
    if settings.PLATFORM_ADMIN_REQUIRE_MFA and not current_user.two_factor_enabled:
        raise HTTPException(
            status_code=status.HTTP_403_FORBIDDEN,
            detail="Two-factor authentication must be enabled for platform administrators",
        )
    return current_user
