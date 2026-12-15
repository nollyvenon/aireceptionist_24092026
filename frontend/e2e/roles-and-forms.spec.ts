import { expect, Page, test } from '@playwright/test'

const API = `http://localhost:${process.env.E2E_API_PORT ?? 8200}/api`

type Account = { email: string; password: string; role: string }
type Accounts = { owner: Account; receptionist: Account; viewer: Account }

function accounts(): Accounts {
  const raw = process.env.E2E_ACCOUNTS
  if (!raw) throw new Error('E2E_ACCOUNTS is missing; the global setup did not seed the database')
  return JSON.parse(raw) as Accounts
}

async function signIn(page: Page, account: Account): Promise<void> {
  await page.goto('/auth/login')
  await page.locator('#email').fill(account.email)
  await page.locator('#password').fill(account.password)
  await page.locator('form button[type="submit"]').click()
  await page.waitForURL('**/dashboard', { timeout: 30_000 })
}

async function token(page: Page): Promise<string> {
  const value = await page.evaluate(() => localStorage.getItem('token'))
  if (!value) throw new Error('No session token after sign-in')
  return value
}

/** Reads the record back from the API, which reads it from the database. */
async function apiList(page: Page, path: string): Promise<{ items: Array<Record<string, unknown>> }> {
  const response = await page.request.get(`${API}${path}`, {
    headers: { Authorization: `Bearer ${await token(page)}` },
  })
  expect(response.status(), `GET ${path}`).toBe(200)
  return response.json()
}

test.describe('owner', () => {
  test('sees the team entry and can invite members', async ({ page }) => {
    await signIn(page, accounts().owner)

    await expect(page.getByRole('link', { name: /Team$/ })).toBeVisible()
    await page.goto('/dashboard/team')
    await expect(page.getByText('Invite someone', { exact: true })).toBeVisible()
  })

  test('creates a contact through the form and the record is stored', async ({ page }) => {
    await signIn(page, accounts().owner)
    await page.goto('/dashboard/contacts')

    await page.locator('#contact-first-name').fill('Playwright')
    await page.locator('#contact-last-name').fill('Pat')
    await page.locator('#contact-email').fill('pat.e2e@example.com')
    await page.getByRole('button', { name: 'Save contact' }).click()

    await expect(page.getByText('Contact saved.')).toBeVisible()
    await expect(page.getByRole('cell', { name: 'Playwright Pat' })).toBeVisible()

    const contacts = await apiList(page, '/v1/contacts?page=1&page_size=50')
    const stored = contacts.items.find((item) => item.email === 'pat.e2e@example.com')
    expect(stored, 'the contact was not found in the database').toBeTruthy()
    expect(stored?.first_name).toBe('Playwright')
    expect(stored?.last_name).toBe('Pat')
  })

  test('creates a company through the form and the record is stored', async ({ page }) => {
    await signIn(page, accounts().owner)
    await page.goto('/dashboard/companies')

    await page.locator('#company-name').fill('Acme E2E Ltd')
    await page.getByRole('button', { name: 'Save company' }).click()

    await expect(page.getByText('Added Acme E2E Ltd.')).toBeVisible()
    const companies = await apiList(page, '/v1/companies?page_size=100')
    expect(companies.items.some((item) => item.name === 'Acme E2E Ltd')).toBeTruthy()
  })
})

test.describe('receptionist', () => {
  test('cannot see team or provider administration', async ({ page }) => {
    await signIn(page, accounts().receptionist)

    await expect(page.getByRole('link', { name: /Contacts$/ })).toBeVisible()
    await expect(page.getByRole('link', { name: /Team$/ })).toHaveCount(0)
    await expect(page.getByRole('link', { name: /Providers$/ })).toHaveCount(0)
  })

  test('can add a contact', async ({ page }) => {
    await signIn(page, accounts().receptionist)
    await page.goto('/dashboard/contacts')

    await expect(page.getByText('Add a contact', { exact: true })).toBeVisible()
    await page.locator('#contact-first-name').fill('Reception')
    await page.getByRole('button', { name: 'Save contact' }).click()

    await expect(page.getByText('Contact saved.')).toBeVisible()
    const contacts = await apiList(page, '/v1/contacts?page=1&page_size=50')
    expect(contacts.items.some((item) => item.first_name === 'Reception')).toBeTruthy()
  })

  test('cannot invite a team member if they open the team page directly', async ({ page }) => {
    await signIn(page, accounts().receptionist)
    await page.goto('/dashboard/team')

    await expect(page.getByText('Invite someone', { exact: true })).toHaveCount(0)
  })
})

test.describe('viewer', () => {
  test('sees records but no create forms or team entry', async ({ page }) => {
    await signIn(page, accounts().viewer)

    await expect(page.getByRole('link', { name: /Team$/ })).toHaveCount(0)
    await page.goto('/dashboard/contacts')
    await expect(page.getByText('Contacts', { exact: true }).first()).toBeVisible()
    await expect(page.getByText('Add a contact', { exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: '+ Add Contact' })).toHaveCount(0)

    await page.goto('/dashboard/companies')
    await expect(page.getByText('Add a company', { exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Save company' })).toHaveCount(0)
  })

  test('cannot invite a team member even on the team page', async ({ page }) => {
    await signIn(page, accounts().viewer)
    await page.goto('/dashboard/team')

    await expect(page.getByText('Invite someone', { exact: true })).toHaveCount(0)
    await expect(page.getByRole('button', { name: 'Send invitation' })).toHaveCount(0)
  })

  test('the API refuses a viewer who tries to create a contact', async ({ page }) => {
    await signIn(page, accounts().viewer)

    const response = await page.request.post(`${API}/v1/contacts`, {
      headers: { Authorization: `Bearer ${await token(page)}` },
      data: { first_name: 'Blocked' },
    })
    expect(response.status()).toBe(403)
  })
})
