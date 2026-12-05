import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import TenantsPage from '@/app/admin/tenants/page'

const mockGet = jest.fn()
const mockPost = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
  }
})

const ACME = {
  id: 't1',
  name: 'Acme Dental',
  slug: 'acme-dental',
  email: 'owner@acme.example.com',
  plan: 'starter',
  is_active: true,
  suspended_at: null,
  suspension_reason: null,
  created_at: '2026-01-02T03:04:05',
}
const GLOBEX = {
  id: 't2',
  name: 'Globex',
  slug: 'globex',
  email: 'owner@globex.example.com',
  plan: 'business',
  is_active: false,
  suspended_at: '2026-02-01T00:00:00',
  suspension_reason: 'Fraud review',
  created_at: null,
}

function page(items: unknown[], total = items.length, offset = 0) {
  return { data: { items, total, limit: 25, offset } }
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockGet.mockResolvedValue(page([ACME, GLOBEX]))
})

it('lists tenants with their status and the reason for a suspension', async () => {
  render(<TenantsPage />)

  expect(await screen.findByText('Acme Dental')).toBeInTheDocument()
  expect(screen.getByText('Globex')).toBeInTheDocument()
  expect(screen.getAllByText('Suspended').length).toBeGreaterThan(0)
  expect(screen.getByText('Fraud review')).toBeInTheDocument()
  expect(screen.getByText('1–2 of 2')).toBeInTheDocument()
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/tenants', {
    params: { limit: 25, offset: 0 },
  })
})

it('shows an empty state and a zero count when nothing matches', async () => {
  mockGet.mockResolvedValue(page([]))

  render(<TenantsPage />)

  expect(await screen.findByText('No tenants match.')).toBeInTheDocument()
  expect(screen.getByText('0 tenants')).toBeInTheDocument()
})

it('searches with the trimmed text and resets to the first page', async () => {
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.change(screen.getByLabelText('Name, slug or email'), { target: { value: '  acme  ' } })
  fireEvent.click(screen.getByRole('button', { name: 'Search' }))

  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/tenants', {
      params: { q: 'acme', limit: 25, offset: 0 },
    })
  )
})

it('filters by status and sends the chosen value', async () => {
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'suspended' } })

  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/tenants', {
      params: { status: 'suspended', limit: 25, offset: 0 },
    })
  )
})

it('suspends an active tenant with a reason and reloads the list', async () => {
  mockPost.mockResolvedValue({ data: { ...ACME, is_active: false } })
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: 'Suspend' }))
  const confirm = screen.getByRole('button', { name: 'Confirm suspension' })
  expect(confirm).toBeDisabled()
  fireEvent.change(screen.getByLabelText('Reason (shown in the audit trail)'), { target: { value: ' Unpaid ' } })
  expect(confirm).toBeEnabled()
  fireEvent.click(confirm)

  expect(await screen.findByText('Acme Dental is suspended. Its users are signed out and cannot sign in until it is reactivated.')).toBeInTheDocument()
  expect(mockPost).toHaveBeenCalledWith('/v1/platform/tenants/t1/suspend', { reason: 'Unpaid' })
  expect(mockGet).toHaveBeenCalledTimes(2)
})

it('closes the suspension form without changing anything', async () => {
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: 'Suspend' }))
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

  expect(screen.queryByRole('button', { name: 'Confirm suspension' })).not.toBeInTheDocument()
  expect(mockPost).not.toHaveBeenCalled()
})

it('shows the server reason when a suspension is refused', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'Tenant is already suspended' } } })
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: 'Suspend' }))
  fireEvent.change(screen.getByLabelText('Reason (shown in the audit trail)'), { target: { value: 'Fraud' } })
  fireEvent.click(screen.getByRole('button', { name: 'Confirm suspension' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Tenant is already suspended')
})

it('falls back to a generic message when a suspension fails without detail', async () => {
  mockPost.mockRejectedValue({})
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: 'Suspend' }))
  fireEvent.change(screen.getByLabelText('Reason (shown in the audit trail)'), { target: { value: 'Fraud' } })
  fireEvent.click(screen.getByRole('button', { name: 'Confirm suspension' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('The tenant could not be suspended.')
})

it('reactivates a suspended tenant', async () => {
  mockPost.mockResolvedValue({ data: { ...GLOBEX, is_active: true } })
  render(<TenantsPage />)
  await screen.findByText('Globex')

  fireEvent.click(screen.getByRole('button', { name: 'Reactivate' }))

  expect(await screen.findByText('Globex is active again.')).toBeInTheDocument()
  expect(mockPost).toHaveBeenCalledWith('/v1/platform/tenants/t2/reactivate')
})

it('shows the server reason when a reactivation fails, with a fallback when there is none', async () => {
  mockPost.mockRejectedValueOnce({ response: { data: { detail: 'Tenant is not suspended' } } })
  render(<TenantsPage />)
  await screen.findByText('Globex')

  fireEvent.click(screen.getByRole('button', { name: 'Reactivate' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Tenant is not suspended')

  mockPost.mockRejectedValueOnce({})
  fireEvent.click(screen.getByRole('button', { name: 'Reactivate' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The tenant could not be reactivated.')
})

it('pages forward and back through the results', async () => {
  mockGet.mockImplementation((_url: string, config: { params: { offset: number } }) =>
    Promise.resolve(page([ACME], 30, config.params.offset))
  )
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  const previous = screen.getByRole('button', { name: 'Previous' })
  const next = screen.getByRole('button', { name: 'Next' })
  expect(previous).toBeDisabled()
  expect(screen.getByText('1–25 of 30')).toBeInTheDocument()

  fireEvent.click(next)
  await waitFor(() => expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/tenants', expect.objectContaining({ params: expect.objectContaining({ offset: 25 }) })))
  expect(await screen.findByText('26–30 of 30')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
  await waitFor(() => expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/tenants', expect.objectContaining({ params: expect.objectContaining({ offset: 0 }) })))
})

it('steps back to the first page without going below zero', async () => {
  mockGet.mockImplementation((_url: string, config: { params: { offset: number } }) =>
    Promise.resolve(page([ACME], 60, config.params.offset))
  )
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  await screen.findByText('26–50 of 60')
  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))

  expect(await screen.findByText('1–25 of 60')).toBeInTheDocument()
})

it('reports a load failure with the server message', async () => {
  mockGet.mockRejectedValue({ response: { data: { detail: 'Not enough permissions' } } })

  render(<TenantsPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
})

it('uses a fallback message when the list cannot be loaded and has no detail', async () => {
  mockGet.mockRejectedValue({})

  render(<TenantsPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('The tenants could not be loaded.')
})

it('links each tenant to its detail page', async () => {
  render(<TenantsPage />)
  await screen.findByText('Acme Dental')

  const row = screen.getByText('Acme Dental').closest('tr') as HTMLElement
  expect(within(row).getByRole('link', { name: 'View' })).toHaveAttribute('href', '/admin/tenants/t1')
})
