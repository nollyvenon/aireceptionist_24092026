import { canConfigure, canDelete, canManageMembers, canWrite, ROLE } from '@/lib/roles'

describe('role rules mirror the API permissions', () => {
  it('lets owners, managers, receptionists, sales and support write', () => {
    for (const role of [ROLE.TENANT_OWNER, ROLE.MANAGER, ROLE.RECEPTIONIST, ROLE.SALES, ROLE.SUPPORT]) {
      expect(canWrite(role)).toBe(true)
    }
  })

  it('denies viewers and platform admins tenant writes', () => {
    expect(canWrite(ROLE.VIEWER)).toBe(false)
    expect(canWrite(ROLE.SUPER_ADMIN)).toBe(false)
  })

  it('lets only owners and managers delete, configure and manage members', () => {
    for (const check of [canDelete, canConfigure, canManageMembers]) {
      expect(check(ROLE.TENANT_OWNER)).toBe(true)
      expect(check(ROLE.MANAGER)).toBe(true)
      expect(check(ROLE.RECEPTIONIST)).toBe(false)
      expect(check(ROLE.VIEWER)).toBe(false)
    }
  })

  it('treats a missing or unknown role as having no rights', () => {
    expect(canWrite(null)).toBe(false)
    expect(canWrite(undefined)).toBe(false)
    expect(canDelete('')).toBe(false)
  })
})
