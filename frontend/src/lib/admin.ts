/**
 * Typed client for the platform administration API (/api/v1/platform/*).
 *
 * The server enforces platform-admin access on every route. The admin layout only hides
 * the console from other users; it is not the security boundary.
 */
import api from '@/lib/api'

export type TenantSummary = {
  id: string
  name: string
  slug: string
  email: string
  plan: string
  is_active: boolean
  suspended_at: string | null
  suspension_reason: string | null
  created_at: string | null
}

export type UsageSummary = {
  period_start: string
  calls_this_month: number
  calls_limit: number | null
  sms_sent_this_month: number
  sms_limit: number | null
  active_seats: number
  seat_limit: number | null
  phone_numbers: number
}

export type TenantDetail = TenantSummary & {
  usage: UsageSummary
  flags: Record<string, boolean>
}

export type Page<T> = { items: T[]; total: number; limit: number; offset: number }

export type Plan = {
  id: string
  code: string
  name: string
  monthly_price_cents: number | null
  currency: string
  calls_per_month: number
  sms_per_month: number
  max_seats: number
  is_active: boolean
  sort_order: number
  created_at: string
  updated_at: string
}

export type PlanInput = {
  code: string
  name: string
  monthly_price_cents: number | null
  currency: string
  calls_per_month: number
  sms_per_month: number
  max_seats: number
  sort_order: number
}

export type FeatureFlagOverride = { tenant_id: string; is_enabled: boolean }

export type FeatureFlag = {
  id: string
  key: string
  description: string
  is_enabled: boolean
  overrides: FeatureFlagOverride[]
  created_at: string
  updated_at: string
}

export type LogLevel = 'info' | 'warning' | 'error'

export type SystemLogEntry = {
  id: string
  level: LogLevel
  component: string
  message: string
  tenant_id: string | null
  details: Record<string, unknown>
  created_at: string
}

export type AuditEntry = {
  id: string
  actor_user_id: string | null
  actor_email: string | null
  action: string
  target_type: string
  target_id: string
  tenant_id: string | null
  changes: Record<string, unknown>
  ip_address: string | null
  user_agent: string | null
  created_at: string
}

export type BackupRun = {
  id: string
  kind: string
  status: 'succeeded' | 'failed'
  started_at: string
  finished_at: string
  size_bytes: number | null
  location: string | null
  error_message: string | null
  created_at: string
}

export type BackupHealth = 'ok' | 'stale' | 'failing' | 'unknown'

export type BackupStatus = {
  health: BackupHealth
  max_age_hours: number
  kinds: { kind: string; required: boolean; last_success_at: string | null; latest_run: BackupRun | null }[]
  recent_runs: BackupRun[]
}

export type TenantQuery = {
  q?: string
  status?: 'active' | 'suspended'
  plan?: string
  limit?: number
  offset?: number
}

export type LogQuery = {
  level?: LogLevel
  component?: string
  tenant_id?: string
  q?: string
  since?: string
  until?: string
  limit?: number
  offset?: number
}

export type AuditQuery = {
  action?: string
  tenant_id?: string
  actor_user_id?: string
  since?: string
  until?: string
  limit?: number
  offset?: number
}

/** Drop unset and empty query values so they never reach the URL. */
function cleanParams<T extends object>(params: T): Record<string, string | number> {
  const out: Record<string, string | number> = {}
  for (const [key, value] of Object.entries(params)) {
    if (value === undefined || value === null || value === '') continue
    out[key] = value as string | number
  }
  return out
}

export const adminApi = {
  listTenants: (query: TenantQuery = {}) =>
    api.get<Page<TenantSummary>>('/v1/platform/tenants', { params: cleanParams(query) }).then(r => r.data),
  getTenant: (id: string) => api.get<TenantDetail>(`/v1/platform/tenants/${id}`).then(r => r.data),
  suspendTenant: (id: string, reason: string) =>
    api.post<TenantSummary>(`/v1/platform/tenants/${id}/suspend`, { reason }).then(r => r.data),
  reactivateTenant: (id: string) =>
    api.post<TenantSummary>(`/v1/platform/tenants/${id}/reactivate`).then(r => r.data),
  changeTenantPlan: (id: string, plan: string) =>
    api.put<TenantSummary>(`/v1/platform/tenants/${id}/plan`, { plan }).then(r => r.data),

  listPlans: (includeInactive = true) =>
    api.get<Plan[]>('/v1/platform/plans', { params: { include_inactive: includeInactive } }).then(r => r.data),
  createPlan: (input: PlanInput) => api.post<Plan>('/v1/platform/plans', input).then(r => r.data),
  updatePlan: (code: string, changes: Partial<PlanInput> & { is_active?: boolean }) =>
    api.patch<Plan>(`/v1/platform/plans/${code}`, changes).then(r => r.data),

  listFlags: () => api.get<FeatureFlag[]>('/v1/platform/feature-flags').then(r => r.data),
  upsertFlag: (key: string, isEnabled: boolean, description?: string) =>
    api
      .put<FeatureFlag>(`/v1/platform/feature-flags/${key}`, {
        is_enabled: isEnabled,
        ...(description !== undefined ? { description } : {}),
      })
      .then(r => r.data),
  setOverride: (key: string, tenantId: string, isEnabled: boolean) =>
    api
      .put<FeatureFlag>(`/v1/platform/feature-flags/${key}/tenants/${tenantId}`, { is_enabled: isEnabled })
      .then(r => r.data),
  removeOverride: (key: string, tenantId: string) =>
    api.delete<FeatureFlag>(`/v1/platform/feature-flags/${key}/tenants/${tenantId}`).then(r => r.data),

  listSystemLogs: (query: LogQuery = {}) =>
    api.get<Page<SystemLogEntry>>('/v1/platform/system-logs', { params: cleanParams(query) }).then(r => r.data),
  listAuditLogs: (query: AuditQuery = {}) =>
    api.get<Page<AuditEntry>>('/v1/platform/audit-logs', { params: cleanParams(query) }).then(r => r.data),

  backupStatus: () => api.get<BackupStatus>('/v1/platform/backups').then(r => r.data),
}

/** Local time for a stored UTC timestamp. The API sends naive UTC values, which JavaScript reads as local without a zone. */
export function formatTimestamp(value: string | null): string {
  if (!value) return '—'
  const withZone = /[zZ]|[+-]\d{2}:?\d{2}$/.test(value) ? value : `${value}Z`
  const date = new Date(withZone)
  return Number.isNaN(date.getTime()) ? value : date.toLocaleString()
}

/** A datetime-local value as an ISO timestamp, or undefined when it is blank or not a valid date. */
export function toIsoOrUndefined(value: string): string | undefined {
  if (!value) return undefined
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? undefined : date.toISOString()
}

/** Whole-currency text for a price in cents, or the contract label when there is no list price. */
export function formatPrice(cents: number | null, currency: string): string {
  if (cents === null) return 'Priced by contract'
  return new Intl.NumberFormat('en-US', { style: 'currency', currency }).format(cents / 100)
}
