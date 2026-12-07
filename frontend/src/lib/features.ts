/**
 * Feature flags for screens that are not finished yet.
 *
 * A flag defaults to off. A navigation entry or page only appears once its
 * backend and UI are complete. Flags are read from NEXT_PUBLIC_FEATURE_* at
 * build time. Each variable is referenced literally so Next.js can inline it
 * into the client bundle.
 */
export type FeatureKey =
  | 'knowledgeBase'
  | 'automations'
  | 'analytics'
  | 'legalPages'
  | 'crm'
  | 'messaging'
  | 'integrations'
  | 'copilot'

export function isFeatureEnabled(feature: FeatureKey): boolean {
  switch (feature) {
    case 'knowledgeBase':
      return process.env.NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE === 'true'
    case 'integrations':
      return process.env.NEXT_PUBLIC_FEATURE_INTEGRATIONS === 'true'
    case 'crm':
      return process.env.NEXT_PUBLIC_FEATURE_CRM === 'true'
    case 'messaging':
      return process.env.NEXT_PUBLIC_FEATURE_MESSAGING === 'true'
    case 'copilot':
      return process.env.NEXT_PUBLIC_FEATURE_COPILOT === 'true'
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
