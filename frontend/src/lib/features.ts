/**
 * Feature flags for screens that are not finished yet.
 *
 * A flag defaults to off. A navigation entry or page only appears once its
 * backend and UI are complete. Flags are read from NEXT_PUBLIC_FEATURE_* at
 * build time. Each variable is referenced literally so Next.js can inline it
 * into the client bundle.
 */
export type FeatureKey = 'knowledgeBase' | 'automations' | 'analytics' | 'legalPages' | 'crm' | 'messaging'

export function isFeatureEnabled(feature: FeatureKey): boolean {
  switch (feature) {
    case 'knowledgeBase':
      return process.env.NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE === 'true'
    case 'crm':
      return process.env.NEXT_PUBLIC_FEATURE_CRM === 'true'
    case 'messaging':
      return process.env.NEXT_PUBLIC_FEATURE_MESSAGING === 'true'
    case 'automations':
      return process.env.NEXT_PUBLIC_FEATURE_AUTOMATIONS === 'true'
    case 'analytics':
      return process.env.NEXT_PUBLIC_FEATURE_ANALYTICS === 'true'
    case 'legalPages':
      return process.env.NEXT_PUBLIC_FEATURE_LEGAL_PAGES === 'true'
    default: {
      const unreachable: never = feature
      throw new Error(`Unknown feature flag: ${String(unreachable)}`)
    }
  }
}

/**
 * Dashboard routes that belong to a feature flag. A route under one of these
 * prefixes is shown only while its flag is on; otherwise the dashboard shows a
 * "not enabled" notice instead of the page and its API calls are not made.
 */
export const FEATURE_ROUTES: readonly { prefix: string; feature: FeatureKey }[] = [
  { prefix: '/dashboard/knowledge-base', feature: 'knowledgeBase' },
  { prefix: '/dashboard/automations', feature: 'automations' },
  { prefix: '/dashboard/analytics', feature: 'analytics' },
  { prefix: '/dashboard/companies', feature: 'crm' },
  { prefix: '/dashboard/leads', feature: 'crm' },
  { prefix: '/dashboard/pipeline', feature: 'crm' },
  { prefix: '/dashboard/tasks', feature: 'crm' },
  { prefix: '/dashboard/inbox', feature: 'messaging' },
  { prefix: '/dashboard/campaigns', feature: 'messaging' },
]

/** Returns the feature that gates a pathname, or null when the route is always available. */
export function featureForPath(pathname: string): FeatureKey | null {
  const match = FEATURE_ROUTES.find(
    route => pathname === route.prefix || pathname.startsWith(`${route.prefix}/`),
  )
  return match ? match.feature : null
}
