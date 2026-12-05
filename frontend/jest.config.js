const nextJest = require('next/jest')

const createJestConfig = nextJest({ dir: './' })

/** @type {import('jest').Config} */
const config = {
  testEnvironment: 'jsdom',
  setupFilesAfterEnv: ['<rootDir>/jest.setup.ts'],
  moduleNameMapper: {
    '^@/(.*)$': '<rootDir>/src/$1',
  },
  testMatch: ['<rootDir>/src/**/__tests__/**/*.test.{ts,tsx}'],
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
    './src/lib/automations.ts': { lines: 90, statements: 90, functions: 90, branches: 90 },
    './src/app/dashboard/automations/page.tsx': { lines: 90, statements: 90, functions: 90, branches: 90 },
  },
}

module.exports = createJestConfig(config)
