/**
 * Helpers for the billing screens: money, usage meters, feature names and dates.
 *
 * Everything here is a pure function, so the billing page only lays out data it has already been given.
 */

export type UsageMeter = {
  used: number
  limit: number | null
  /** 0 to 100, the share of the allowance used. 0 when the plan has no limit. */
  percent: number
  unlimited: boolean
}

const FEATURE_LABELS: Record<string, string> = {
  outbound_calls: 'Outbound calling',
  call_recording: 'Call recording',
  knowledge_base: 'Knowledge base',
  messaging: 'Messaging and campaigns',
  crm: 'CRM',
}

/** Stored and returned timestamps carry no zone. They are UTC, so a zone is added before parsing. */
function parseUtc(iso: string): Date {
  const hasZone = /(?:[zZ]|[+-]\d{2}:?\d{2})$/.test(iso)
  return new Date(hasZone ? iso : `${iso}Z`)
}

/** Money in minor units (cents) as a currency string, for example $149.00. */
export function formatCents(cents: number, currency: string): string {
  return new Intl.NumberFormat('en-US', {
    style: 'currency',
    currency: (currency || 'usd').toUpperCase(),
    maximumFractionDigits: 2,
  }).format(cents / 100)
}

/** How much of a plan allowance is used. A null limit means the plan has no cap. */
export function usageMeter(used: number, limit: number | null): UsageMeter {
  if (limit === null) {
    return { used, limit: null, percent: 0, unlimited: true }
  }
  if (limit <= 0) {
    return { used, limit, percent: used > 0 ? 100 : 0, unlimited: false }
  }
  return { used, limit, percent: Math.min(100, Math.round((used / limit) * 100)), unlimited: false }
}

/** The feature name a plan includes, in words a workspace owner reads. Unknown keys are shown as they are. */
export function featureLabel(feature: string): string {
  return FEATURE_LABELS[feature] ?? feature
}

/** A date for display, in the viewer's locale. A missing or unreadable value shows as a dash. */
export function formatDate(iso: string | null | undefined): string {
  if (!iso) return '—'
  const date = parseUtc(iso)
  if (Number.isNaN(date.getTime())) return '—'
  return date.toLocaleDateString('en-US', { year: 'numeric', month: 'short', day: 'numeric' })
}

/** Sends the browser to a Stripe-hosted page. Kept in one place so the screen can be tested without navigating. */
export function redirectTo(url: string): void {
  window.location.assign(url)
}
