import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import TenantDetailPage from '@/app/admin/tenants/[id]/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPut = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      put: (...args: unknown[]) => mockPut(...args),
    },
  }
})

const TENANT_ID = 't1'

function detail(overrides: Record<string, unknown> = {}) {
  return {
    id: TENANT_ID,
    name: 'Acme Dental',
    slug: 'acme-dental',
    email: 'owner@acme.example.com',
    plan: 'starter',
    is_active: true,
    suspended_at: null,
    suspension_reason: null,
    created_at: '2026-01-02T03:04:05',
    usage: {
      period_start: '2026-12-01T00:00:00',
      calls_this_month: 12,
      calls_limit: 500,
      sms_sent_this_month: 3,
      sms_limit: null,
      active_seats: 2,
      seat_limit: 3,
      phone_numbers: 1,
    },
    flags: { new_checkout: true, beta_reports: false },
    ...overrides,
  }
}

const PLANS = [
  { code: 'starter', name: 'Starter', is_active: true },
  { code: 'business', name: 'Business', is_active: true },
  { code: 'legacy', name: 'Legacy', is_active: false },
]

function route(tenant: unknown, plans = PLANS) {
  mockGet.mockImplementation((url: string) => {
    if (url === `/v1/platform/tenants/${TENANT_ID}`) return Promise.resolve({ data: tenant })
    if (url === '/v1/platform/plans') return Promise.resolve({ data: plans })
    return Promise.reject(new Error(`unexpected ${url}`))
  })
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPut.mockReset()
})

it('shows the tenant, its usage against limits, and its effective flags', async () => {
  route(detail())

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByRole('heading', { name: 'Acme Dental' })).toBeInTheDocument()
  expect(screen.getByText('12 of 500')).toBeInTheDocument()
  expect(screen.getByText('3 (no limit recorded for this plan)')).toBeInTheDocument()
  expect(screen.getByText('2 of 3')).toBeInTheDocument()
  expect(screen.getByText('1')).toBeInTheDocument()
  expect(screen.getByText('new_checkout')).toBeInTheDocument()
  expect(screen.getByText('beta_reports')).toBeInTheDocument()
  expect(screen.getByText('Off')).toBeInTheDocument()
})

it('says when no flags are defined', async () => {
  route(detail({ flags: {} }))

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByText('No feature flags are defined.')).toBeInTheDocument()
})

it('suspends an active tenant with a reason, then reloads', async () => {
  route(detail())
  mockPost.mockResolvedValue({ data: { is_active: false } })
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)
  await screen.findByRole('heading', { name: 'Acme Dental' })

  const submit = screen.getByRole('button', { name: 'Suspend tenant' })
  expect(submit).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Reason for suspension'), { target: { value: ' Chargeback ' } })
  fireEvent.click(submit)

  expect(await screen.findByRole('status')).toHaveTextContent('Acme Dental is suspended.')
  expect(mockPost).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT_ID}/suspend`, { reason: 'Chargeback' })
  await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(4))
})

it('shows the server reason when a suspension is refused', async () => {
  route(detail())
  mockPost.mockRejectedValue({ response: { data: { detail: 'You cannot suspend the workspace you administer the platform from' } } })
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)
  await screen.findByRole('heading', { name: 'Acme Dental' })

  fireEvent.change(screen.getByLabelText('Reason for suspension'), { target: { value: 'Fraud' } })
  fireEvent.click(screen.getByRole('button', { name: 'Suspend tenant' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('You cannot suspend the workspace')
})

it('falls back to a generic message when a suspension fails without detail', async () => {
  route(detail())
  mockPost.mockRejectedValue({})
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)
  await screen.findByRole('heading', { name: 'Acme Dental' })

  fireEvent.change(screen.getByLabelText('Reason for suspension'), { target: { value: 'Fraud' } })
  fireEvent.click(screen.getByRole('button', { name: 'Suspend tenant' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('The tenant could not be suspended.')
})

it('shows the suspension reason and reactivates a suspended tenant', async () => {
  route(detail({ is_active: false, suspended_at: '2026-02-01T00:00:00', suspension_reason: 'Fraud review' }))
  mockPost.mockResolvedValue({ data: { is_active: true } })
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByText('Reason: Fraud review')).toBeInTheDocument()
  fireEvent.click(screen.getByRole('button', { name: 'Reactivate tenant' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Acme Dental is active again.')
  expect(mockPost).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT_ID}/reactivate`)
})

it('shows a reactivation failure with its fallback text', async () => {
  route(detail({ is_active: false, suspension_reason: 'Fraud review' }))
  mockPost.mockRejectedValue({})
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  fireEvent.click(await screen.findByRole('button', { name: 'Reactivate tenant' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('The tenant could not be reactivated.')
})

it('moves the tenant to another active plan and not to an inactive one', async () => {
  route(detail())
  mockPut.mockResolvedValue({ data: { plan: 'business' } })
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)
  await screen.findByRole('heading', { name: 'Acme Dental' })

  const select = screen.getByLabelText('Move to plan')
  expect(screen.queryByRole('option', { name: 'Legacy (legacy)' })).not.toBeInTheDocument()
  expect(screen.getByRole('option', { name: 'Business (business)' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Change plan' })).toBeDisabled()

  fireEvent.change(select, { target: { value: 'business' } })
  fireEvent.click(screen.getByRole('button', { name: 'Change plan' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Acme Dental moved to business.')
  expect(mockPut).toHaveBeenCalledWith(`/v1/platform/tenants/${TENANT_ID}/plan`, { plan: 'business' })
})

it('shows the plan refusal from the server', async () => {
  route(detail())
  mockPut.mockRejectedValue({ response: { data: { detail: 'Tenant is already on this plan' } } })
  render(<TenantDetailPage params={{ id: TENANT_ID }} />)
  await screen.findByRole('heading', { name: 'Acme Dental' })

  fireEvent.change(screen.getByLabelText('Move to plan'), { target: { value: 'business' } })
  fireEvent.click(screen.getByRole('button', { name: 'Change plan' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Tenant is already on this plan')
})

it('shows a loading line, then the load error with the server message', async () => {
  mockGet.mockRejectedValue({ response: { data: { detail: 'Tenant not found' } } })

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Tenant not found')
  expect(screen.getByRole('link', { name: 'Back to tenants' })).toHaveAttribute('href', '/admin/tenants')
})

it('shows loading until the tenant arrives', () => {
  mockGet.mockReturnValue(new Promise(() => {}))

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(screen.getByText('Loading…')).toBeInTheDocument()
})

it('uses a fallback load message when the failure has no detail', async () => {
  mockGet.mockRejectedValue({})

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByRole('alert')).toHaveTextContent('The tenant could not be loaded.')
})

it('explains a suspended tenant without a recorded reason gracefully', async () => {
  route(detail({ is_active: false, suspended_at: null, suspension_reason: null }))

  render(<TenantDetailPage params={{ id: TENANT_ID }} />)

  expect(await screen.findByText('Since: —')).toBeInTheDocument()
})
