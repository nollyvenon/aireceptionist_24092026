/**
 * Role rules for the web app. These mirror backend/app/security/permissions.py.
 * The API enforces every rule; the UI uses these only to hide or disable controls
 * a role cannot use, so a user never sees a button that is guaranteed to return 403.
 */

export const ROLE = {
  SUPER_ADMIN: 'super_admin',
  TENANT_OWNER: 'tenant_owner',
  MANAGER: 'manager',
  RECEPTIONIST: 'receptionist',
  SALES: 'sales',
  SUPPORT: 'support',
  VIEWER: 'viewer',
} as const

export type Role = (typeof ROLE)[keyof typeof ROLE]

/** Creating and editing CRM and messaging records. */
export const WRITE_ROLES: readonly string[] = [
  ROLE.TENANT_OWNER,
  ROLE.MANAGER,
  ROLE.RECEPTIONIST,
  ROLE.SALES,
  ROLE.SUPPORT,
]

/** Deleting records. */
export const DELETE_ROLES: readonly string[] = [ROLE.TENANT_OWNER, ROLE.MANAGER]

/** Configuring the AI receptionist, phone numbers and provider connections. */
export const CONFIG_ROLES: readonly string[] = [ROLE.TENANT_OWNER, ROLE.MANAGER]

/** Inviting, changing and deactivating team members. */
export const MEMBER_MANAGE_ROLES: readonly string[] = [ROLE.TENANT_OWNER, ROLE.MANAGER]

/** Viewing billing. Changing the plan is owner-only. */
export const BILLING_READ_ROLES: readonly string[] = [ROLE.TENANT_OWNER, ROLE.MANAGER]

/** Cancelling the subscription and upgrading the plan. Owner-only. */
export const BILLING_ADMIN_ROLES: readonly string[] = [ROLE.TENANT_OWNER]

export function canWrite(role: string | null | undefined): boolean {
  return !!role && WRITE_ROLES.includes(role)
}

export function canDelete(role: string | null | undefined): boolean {
  return !!role && DELETE_ROLES.includes(role)
}

export function canConfigure(role: string | null | undefined): boolean {
  return !!role && CONFIG_ROLES.includes(role)
}

export function canManageMembers(role: string | null | undefined): boolean {
  return !!role && MEMBER_MANAGE_ROLES.includes(role)
}

export function canAdministerBilling(role: string | null | undefined): boolean {
  return !!role && BILLING_ADMIN_ROLES.includes(role)
}
