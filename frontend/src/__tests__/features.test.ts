import { FEATURE_ROUTES, featureForPath, isFeatureEnabled } from '@/lib/features'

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

describe('featureForPath', () => {
  it.each([
    ['/dashboard/knowledge-base', 'knowledgeBase'],
    ['/dashboard/automations', 'automations'],
    ['/dashboard/analytics', 'analytics'],
    ['/dashboard/companies', 'crm'],
    ['/dashboard/leads', 'crm'],
    ['/dashboard/pipeline', 'crm'],
    ['/dashboard/tasks', 'crm'],
    ['/dashboard/inbox', 'messaging'],
    ['/dashboard/campaigns', 'messaging'],
    ['/dashboard/campaigns/templates', 'messaging'],
    ['/dashboard/inbox/conversation-123', 'messaging'],
  ] as const)('gates %s behind %s', (pathname, feature) => {
    expect(featureForPath(pathname)).toBe(feature)
  })

  it.each([
    '/dashboard',
    '/dashboard/contacts',
    '/dashboard/contacts/42',
    '/dashboard/calls',
    '/dashboard/settings/providers',
    '/dashboard/leadership',
    '/auth/login',
  ])('leaves %s available', pathname => {
    expect(featureForPath(pathname)).toBeNull()
  })

  it('maps every flagged route exactly once', () => {
    const prefixes = FEATURE_ROUTES.map(route => route.prefix)
    expect(new Set(prefixes).size).toBe(prefixes.length)
    expect(prefixes.every(prefix => prefix.startsWith('/dashboard/'))).toBe(true)
  })
})
