import { isFeatureEnabled } from '@/lib/features'

describe('isFeatureEnabled', () => {
  const originalEnv = process.env

  beforeEach(() => {
    process.env = { ...originalEnv }
  })

  afterEach(() => {
    process.env = originalEnv
  })

  it.each([
    ['knowledgeBase', 'NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE'],
    ['automations', 'NEXT_PUBLIC_FEATURE_AUTOMATIONS'],
    ['analytics', 'NEXT_PUBLIC_FEATURE_ANALYTICS'],
    ['legalPages', 'NEXT_PUBLIC_FEATURE_LEGAL_PAGES'],
    ['crm', 'NEXT_PUBLIC_FEATURE_CRM'],
    ['messaging', 'NEXT_PUBLIC_FEATURE_MESSAGING'],
    ['integrations', 'NEXT_PUBLIC_FEATURE_INTEGRATIONS'],
    ['copilot', 'NEXT_PUBLIC_FEATURE_COPILOT'],
  ] as const)('%s is off unless %s is exactly "true"', (feature, variable) => {
    delete process.env[variable]
    expect(isFeatureEnabled(feature)).toBe(false)

    process.env[variable] = 'false'
    expect(isFeatureEnabled(feature)).toBe(false)

    process.env[variable] = 'TRUE'
    expect(isFeatureEnabled(feature)).toBe(false)

    process.env[variable] = 'true'
    expect(isFeatureEnabled(feature)).toBe(true)
  })

  it('rejects an unknown flag name instead of returning a silent default', () => {
    expect(() => isFeatureEnabled('unknownFeature' as never)).toThrow(
      'Unknown feature flag: unknownFeature',
    )
  })
})
