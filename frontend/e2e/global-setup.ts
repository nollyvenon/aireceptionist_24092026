import { execFileSync } from 'child_process'
import path from 'path'

/**
 * Empties the E2E database and seeds one workspace with an owner, a receptionist and a viewer.
 * The accounts are passed to the tests through E2E_ACCOUNTS.
 */
export default function globalSetup(): void {
  const backendDir = path.resolve(__dirname, '..', '..', 'backend')
  const databaseUrl =
    process.env.E2E_DATABASE_URL ?? 'postgresql://postgres:postgres@localhost:5432/voicedesk_e2e'

  const output = execFileSync('python', ['scripts/seed_e2e.py'], {
    cwd: backendDir,
    env: { ...process.env, DATABASE_URL: databaseUrl, PROVIDER_ENCRYPTION_KEY: 'U7BqlFEiFtRDKYZLwfJDlcWT1t9W8e7l0ID9lD6Ec9c=', SECRET_KEY: 'e2e-only-secret-key-that-is-long-enough-for-validation' },
    encoding: 'utf8',
  })

  // The seed prints one JSON line; anything before it is logging.
  const json = output.trim().split('\n').pop() ?? '{}'
  JSON.parse(json)
  process.env.E2E_ACCOUNTS = json
}
