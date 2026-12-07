import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import AuditPage from '@/app/admin/audit/page'

const mockGet = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
    },
  }
})

const TENANT = '11111111-1111-4111-8111-111111111111'

const SUSPENSION = {
  id: 'audit-1',
  actor_email: 'admin@example.test',
  action: 'tenant.suspended',
  target_type: 'tenant',
  target_id: TENANT,
  tenant_id: TENANT,
  changes: { is_active: { from: true, to: false } },
  ip_address: '203.0.113.7',
  created_at: '2026-03-01T10:00:00',
}
const CLI_GRANT = {
  id: 'audit-2',
  actor_email: null,
  action: 'platform_admin.granted',
  target_type: 'user',
  target_id: 'user-9',
  tenant_id: null,
  changes: {},
  ip_address: null,
  created_at: null,
}

function page(items: unknown[], total = items.length, offset = 0) {
  return { data: { items, total, limit: 50, offset } }
}

beforeEach(() => {
  mockGet.mockReset()
  mockGet.mockResolvedValue(page([SUSPENSION, CLI_GRANT]))
})

it('lists each action with its actor, target, tenant and changes', async () => {
  render(<AuditPage />)

  expect(await screen.findByText('admin@example.test')).toBeInTheDocument()
  expect(screen.getByText('Operator CLI')).toBeInTheDocument()
  expect(screen.getByText('tenant.suspended')).toBeInTheDocument()
  expect(screen.getByText('platform_admin.granted')).toBeInTheDocument()
  expect(screen.getByText('from 203.0.113.7')).toBeInTheDocument()
  expect(screen.getByText(`tenant ${TENANT}`)).toBeInTheDocument()
  expect(screen.getByText(JSON.stringify(SUSPENSION.changes))).toBeInTheDocument()
  expect(screen.getByText('1–2 of 2')).toBeInTheDocument()
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/audit-logs', { params: { limit: 50, offset: 0 } })
})

it('says when no actions match', async () => {
  mockGet.mockResolvedValue(page([]))

  render(<AuditPage />)

  expect(await screen.findByText('No actions match.')).toBeInTheDocument()
  expect(screen.getByText('0 actions')).toBeInTheDocument()
})

it('sends the action, tenant and time range, trimmed, with the time range as ISO', async () => {
  render(<AuditPage />)
  await screen.findByText('admin@example.test')

  fireEvent.change(screen.getByLabelText('Action'), { target: { value: ' tenant.suspended ' } })
  fireEvent.change(screen.getByLabelText('Tenant id'), { target: { value: ` ${TENANT} ` } })
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-03-01T09:00' } })
  fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-03-01T11:00' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))

  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/audit-logs', {
      params: {
        action: 'tenant.suspended',
        tenant_id: TENANT,
        since: new Date('2026-03-01T09:00').toISOString(),
        until: new Date('2026-03-01T11:00').toISOString(),
        limit: 50,
        offset: 0,
      },
    })
  )
})

it('refuses a tenant id that is not a UUID without querying the server again', async () => {
  render(<AuditPage />)
  await screen.findByText('admin@example.test')

  fireEvent.change(screen.getByLabelText('Tenant id'), { target: { value: 'nope' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Enter the tenant id as a UUID.')
  expect(mockGet).toHaveBeenCalledTimes(1)
})

it('clears the filters and returns to the unfiltered trail', async () => {
  render(<AuditPage />)
  await screen.findByText('admin@example.test')

  fireEvent.change(screen.getByLabelText('Action'), { target: { value: 'tenant.reactivated' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/audit-logs', {
      params: { action: 'tenant.reactivated', limit: 50, offset: 0 },
    })
  )

  fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/audit-logs', { params: { limit: 50, offset: 0 } })
  )
  expect(screen.getByLabelText('Action')).toHaveValue('')
})

it('pages through the trail fifty entries at a time', async () => {
  mockGet.mockImplementation((_url: string, config: { params: { offset: number } }) =>
    Promise.resolve(page([SUSPENSION], 60, config.params.offset))
  )
  render(<AuditPage />)

  expect(await screen.findByText('1–50 of 60')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('51–60 of 60')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
  expect(await screen.findByText('1–50 of 60')).toBeInTheDocument()
})

it('reports a failed load with its reason, then with a fallback', async () => {
  mockGet.mockRejectedValueOnce({ response: { data: { detail: 'Not enough permissions' } } })
  const first = render(<AuditPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
  first.unmount()

  mockGet.mockRejectedValueOnce({})
  render(<AuditPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The audit trail could not be loaded.')
})
