const nextJest = require('next/jest')

const createJestConfig = nextJest({ dir: './' })

/** @type {import('jest').Config} */
const config = {
  testEnvironment: 'jsdom',
  // The suite renders large admin and builder screens. Under a parallel run a multi-step
  // interaction can take longer than Jest's 5 second default, so the limit is raised.
  testTimeout: 30000,
  setupFilesAfterEnv: ['<rootDir>/jest.setup.ts'],
  moduleNameMapper: {
    '^@/(.*)$': '<rootDir>/src/$1',
  },
  // Relative patterns: a <rootDir>-prefixed glob breaks test discovery on Windows paths.
  roots: ['<rootDir>/src'],
  testMatch: ['**/__tests__/**/*.test.{ts,tsx}'],
  collectCoverageFrom: ['src/**/*.{ts,tsx}', '!src/**/*.d.ts'],
  coverageReporters: ['text', 'lcov'],
  // Gate for every file changed in Phase 0. Repo-wide thresholds are added in Phase 13.
  coverageThreshold: {
    './src/lib/api.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/lib/features.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/auth/login/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/dashboard/layout.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/lib/providers.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/dashboard/settings/providers/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/lib/billing.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/dashboard/billing/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    // Platform admin console (phase 11). The `*` segment matches the `[id]` route folder.
    './src/lib/admin.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/layout.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/tenants/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/tenants/*/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/plans/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/feature-flags/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/system-logs/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/audit/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/admin/backups/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/lib/automations.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/dashboard/automations/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
  },
}

module.exports = createJestConfig(config)
