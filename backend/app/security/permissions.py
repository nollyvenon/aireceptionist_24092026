"""Tenant role matrix.

Reads are open to every authenticated member of the tenant. Writes, deletes,
configuration and billing are restricted to the role sets below. super_admin is
a platform role with no tenant-scoped permissions here; the platform admin
surface is separate.
"""

from app.models.models import RoleEnum

# Staff who create and edit day-to-day records.
WRITE_ROLES = (
    RoleEnum.TENANT_OWNER,
    RoleEnum.MANAGER,
    RoleEnum.RECEPTIONIST,
    RoleEnum.SALES,
    RoleEnum.SUPPORT,
)

# Deleting records is limited to managers and owners.
DELETE_ROLES = (RoleEnum.TENANT_OWNER, RoleEnum.MANAGER)

# Configuration of the AI receptionist and its phone numbers.
CONFIG_ROLES = (RoleEnum.TENANT_OWNER, RoleEnum.MANAGER)

# Billing: owners change the plan or cancel; owners and managers can view it.
BILLING_ADMIN_ROLES = (RoleEnum.TENANT_OWNER,)
BILLING_READ_ROLES = (RoleEnum.TENANT_OWNER, RoleEnum.MANAGER)

# Roles a tenant can assign to a member. super_admin is a platform role and is never assignable here.
INVITABLE_ROLES = (
    RoleEnum.TENANT_OWNER,
    RoleEnum.MANAGER,
    RoleEnum.RECEPTIONIST,
    RoleEnum.SALES,
    RoleEnum.SUPPORT,
    RoleEnum.VIEWER,
)

# Who can invite, revoke and change members. Managers cannot touch owners (enforced in users.py).
MEMBER_MANAGE_ROLES = (RoleEnum.TENANT_OWNER, RoleEnum.MANAGER)

# Bulk export of contact data (personal data leaves the system) is limited to owners and managers.
EXPORT_ROLES = (RoleEnum.TENANT_OWNER, RoleEnum.MANAGER)
