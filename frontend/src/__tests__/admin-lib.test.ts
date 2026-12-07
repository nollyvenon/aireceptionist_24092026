import { adminApi, formatPrice, formatTimestamp, toIsoOrUndefined } from '@/lib/admin'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPut = jest.fn()
const mockPatch = jest.fn()
const mockDelete = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      put: (...args: unknown[]) => mockPut(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

const ok = (data: unknown) => Promise.resolve({ data })
const TENANT = '11111111-1111-4111-8111-111111111111'

beforeEach(() => {
  for (const fn of [mockGet, mockPost, mockPut, mockPatch, mockDelete]) {
    fn.mockReset()
    fn.mockImplementation(() => ok({}))
  }
})

describe('adminApi tenant calls', () => {
  it('drops empty and unset query values before they reach the URL', async () => {
    await adminApi.listTenants({ q: '', status: 'suspended', plan: undefined, limit: 25, offset: 0 })

    expect(mockGet).toHaveBeenCalledWith('/v1/platform/tenants', {
      params: { status: 'suspended', limit: 25, offset: 0 },
    })
  })

  it('lists every tenant with no filters when called without arguments', async () => {
    await adminApi.listTenants()

    expect(mockGet).toHaveBeenCalledWith('/v1/platform/tenants', { params: {} })
  })

  it('loads one tenant, suspends with a reason, reactivates and changes the plan', async () => {
    await adminApi.getTenant(TENANT)
    await adminApi.suspendTenant(TENANT, 'Fraud review')
    await adminApi.reactivateTenant(TENANT)
    await adminApi.changeTenantPlan(TENANT, 'business')

    expect(mockGet).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT}`)
    expect(mockPost).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT}/suspend`, { reason: 'Fraud review' })
    expect(mockPost).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT}/reactivate`)
    expect(mockPut).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT}/plan`, { plan: 'business' })
  })
})

describe('adminApi plan calls', () => {
  it('includes inactive plans by default and asks for active plans only when told to', async () => {
    await adminApi.listPlans()
    await adminApi.listPlans(false)

    expect(mockGet).toHaveBeenNthCalledWith(1, '/v1/platform/plans', { params: { include_inactive: true } })
    expect(mockGet).toHaveBeenNthCalledWith(2, '/v1/platform/plans', { params: { include_inactive: false } })
  })

  it('sends plan creates and updates', async () => {
    await adminApi.createPlan({
      code: 'growth',
      name: 'Growth',
      monthly_price_cents: null,
      currency: 'USD',
      calls_per_month: 1,
      sms_per_month: 2,
      max_seats: 3,
      sort_order: 0,
    })
    await adminApi.updatePlan('growth', { is_active: false })

    expect(mockPost).toHaveBeenCalledWith('/v1/platform/plans', expect.objectContaining({ code: 'growth' }))
    expect(mockPatch).toHaveBeenCalledWith('/v1/platform/plans/growth', { is_active: false })
  })
})

describe('adminApi feature flag calls', () => {
  it('sends a description only when one is given', async () => {
    await adminApi.upsertFlag('new_checkout', true)
    await adminApi.upsertFlag('new_checkout', false, 'Checkout v2')

    expect(mockPut).toHaveBeenNthCalledWith(1, '/v1/platform/feature-flags/new_checkout', { is_enabled: true })
    expect(mockPut).toHaveBeenNthCalledWith(2, '/v1/platform/feature-flags/new_checkout', {
      is_enabled: false,
      description: 'Checkout v2',
    })
  })

  it('lists flags and sets or removes a workspace override', async () => {
    await adminApi.listFlags()
    await adminApi.setOverride('new_checkout', TENANT, true)
    await adminApi.removeOverride('new_checkout', TENANT)

    expect(mockGet).toHaveBeenCalledWith('/v1/platform/feature-flags')
    expect(mockPut).toHaveBeenCalledWith(`/v1/platform/feature-flags/new_checkout/tenants/${TENANT}`, { is_enabled: true })
    expect(mockDelete).toHaveBeenCalledWith(`/v1/platform/feature-flags/new_checkout/tenants/${TENANT}`)
  })
})

describe('adminApi log and backup calls', () => {
  it('filters the system log and the audit trail and reads backup status', async () => {
    await adminApi.listSystemLogs({ level: 'error', component: 'backup', limit: 50, offset: 0 })
    await adminApi.listSystemLogs()
    await adminApi.listAuditLogs({ action: 'tenant.suspended', since: '2026-01-01T00:00:00.000Z' })
    await adminApi.listAuditLogs()
    await adminApi.backupStatus()

    expect(mockGet).toHaveBeenNthCalledWith(1, '/v1/platform/system-logs', {
      params: { level: 'error', component: 'backup', limit: 50, offset: 0 },
    })
    expect(mockGet).toHaveBeenNthCalledWith(2, '/v1/platform/system-logs', { params: {} })
    expect(mockGet).toHaveBeenNthCalledWith(3, '/v1/platform/audit-logs', {
      params: { action: 'tenant.suspended', since: '2026-01-01T00:00:00.000Z' },
    })
    expect(mockGet).toHaveBeenNthCalledWith(4, '/v1/platform/audit-logs', { params: {} })
    expect(mockGet).toHaveBeenNthCalledWith(5, '/v1/platform/backups')
  })

  it('resolves to the response body, not the response', async () => {
    mockGet.mockImplementationOnce(() => ok({ health: 'ok' }))

    await expect(adminApi.backupStatus()).resolves.toEqual({ health: 'ok' })
  })
})

describe('formatTimestamp', () => {
  it('shows a dash for a missing value', () => {
    expect(formatTimestamp(null)).toBe('—')
  })

  it('reads a naive UTC value as UTC and keeps values that already carry a zone', () => {
    expect(formatTimestamp('2026-05-01T10:00:00')).toBe(new Date('2026-05-01T10:00:00Z').toLocaleString())
    expect(formatTimestamp('2026-05-01T10:00:00+02:00')).toBe(new Date('2026-05-01T10:00:00+02:00').toLocaleString())
  })

  it('returns the raw text when it is not a date', () => {
    expect(formatTimestamp('not-a-date')).toBe('not-a-date')
  })
})

describe('formatPrice', () => {
  it('shows the contract label when a plan has no list price', () => {
    expect(formatPrice(null, 'USD')).toBe('Priced by contract')
  })

  it('formats cents as currency', () => {
    expect(formatPrice(4900, 'USD')).toBe('$49.00')
  })
})

describe('toIsoOrUndefined', () => {
  it('returns undefined for blank or invalid input and an ISO string otherwise', () => {
    expect(toIsoOrUndefined('')).toBeUndefined()
    expect(toIsoOrUndefined('not a date')).toBeUndefined()
    expect(toIsoOrUndefined('2026-05-01T10:00')).toBe(new Date('2026-05-01T10:00').toISOString())
  })
})
