import { defineConfig, devices } from '@playwright/test'
import path from 'path'

// Browser tests run the real API and web app against a disposable database.
// E2E_DATABASE_URL must point at a database that can be emptied; the seed step truncates it.
const databaseUrl =
  process.env.E2E_DATABASE_URL ?? 'postgresql://postgres:postgres@localhost:5432/voicedesk_e2e'
const backendDir = path.resolve(__dirname, '..', 'backend')
// Ports can be overridden when the defaults are taken on this machine.
const apiPort = Number(process.env.E2E_API_PORT ?? 8200)
const webPort = Number(process.env.E2E_WEB_PORT ?? 3200)

// Test-only values. They are never used outside the E2E run.
const backendEnv = {
  ENVIRONMENT: 'development',
  DATABASE_URL: databaseUrl,
  SECRET_KEY: 'e2e-only-secret-key-that-is-long-enough-for-validation',
  PROVIDER_ENCRYPTION_KEY: 'U7BqlFEiFtRDKYZLwfJDlcWT1t9W8e7l0ID9lD6Ec9c=',
  ALLOWED_HOSTS: '["localhost","127.0.0.1"]',
  PUBLIC_BASE_URL: `http://localhost:${webPort}`,
  CORS_ORIGINS: `["http://localhost:${webPort}"]`,
  RATE_LIMIT_ENABLED: 'false',
  CRM_MODULE_ENABLED: 'true',
  MESSAGING_MODULE_ENABLED: 'true',
}

export default defineConfig({
  testDir: './e2e',
  // Production build keeps the browser run stable; the dev server recompiles mid-run on Windows.
  expect: { timeout: 15_000 },
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list'], ['html', { open: 'never', outputFolder: 'playwright-report' }]],
  globalSetup: require.resolve('./e2e/global-setup'),
  use: {
    baseURL: `http://localhost:${webPort}`,
    trace: 'retain-on-failure',
    screenshot: 'only-on-failure',
  },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: [
    {
      command: `python -m uvicorn app.main:app --port ${apiPort}`,
      cwd: backendDir,
      url: `http://localhost:${apiPort}/health`,
      env: backendEnv,
      reuseExistingServer: false,
      timeout: 120_000,
    },
    {
      command: `npm run build && npm run start -- -p ${webPort}`,
      url: `http://localhost:${webPort}/auth/login`,
      env: {
        NEXT_PUBLIC_API_URL: `http://localhost:${apiPort}/api`,
        NEXT_PUBLIC_FEATURE_CRM: 'true',
        NEXT_PUBLIC_FEATURE_MESSAGING: 'true',
      },
      reuseExistingServer: false,
      timeout: 900_000,
    },
  ],
})
