import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import SystemLogsPage from '@/app/admin/system-logs/page'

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

const ERROR_ENTRY = {
  id: 'log-1',
  level: 'error',
  component: 'backup',
  message: 'Backup upload failed',
  details: { exit_code: 2 },
  tenant_id: TENANT,
  created_at: '2026-03-01T10:00:00',
}
const INFO_ENTRY = {
  id: 'log-2',
  level: 'info',
  component: 'billing',
  message: 'Invoice sent',
  details: {},
  tenant_id: null,
  created_at: null,
}

function page(items: unknown[], total = items.length, offset = 0) {
  return { data: { items, total, limit: 50, offset } }
}

beforeEach(() => {
  mockGet.mockReset()
  mockGet.mockResolvedValue(page([ERROR_ENTRY, INFO_ENTRY]))
})

it('lists entries with their level, component, details and tenant', async () => {
  render(<SystemLogsPage />)

  expect(await screen.findByText('Backup upload failed')).toBeInTheDocument()
  expect(screen.getByText('Invoice sent')).toBeInTheDocument()
  expect(screen.getByText('error')).toHaveClass('text-red-700')
  expect(screen.getByText('info')).toHaveClass('text-gray-700')
  expect(screen.getByText('{"exit_code":2}')).toBeInTheDocument()
  expect(screen.getByText(TENANT)).toBeInTheDocument()
  expect(screen.getAllByText('—')).toHaveLength(2)
  expect(screen.getByText('1–2 of 2')).toBeInTheDocument()
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/system-logs', { params: { limit: 50, offset: 0 } })
})

it('says when no entries match', async () => {
  mockGet.mockResolvedValue(page([]))

  render(<SystemLogsPage />)

  expect(await screen.findByText('No entries match.')).toBeInTheDocument()
  expect(screen.getByText('0 entries')).toBeInTheDocument()
})

it('sends every filter, trimmed, with the time range converted to ISO', async () => {
  render(<SystemLogsPage />)
  await screen.findByText('Backup upload failed')

  fireEvent.change(screen.getByLabelText('Level'), { target: { value: 'error' } })
  fireEvent.change(screen.getByLabelText('Component'), { target: { value: ' backup ' } })
  fireEvent.change(screen.getByLabelText('Tenant id'), { target: { value: ` ${TENANT} ` } })
  fireEvent.change(screen.getByLabelText('Message contains'), { target: { value: ' failed ' } })
  fireEvent.change(screen.getByLabelText('From'), { target: { value: '2026-03-01T09:00' } })
  fireEvent.change(screen.getByLabelText('To'), { target: { value: '2026-03-01T11:00' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))

  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/system-logs', {
      params: {
        level: 'error',
        component: 'backup',
        tenant_id: TENANT,
        q: 'failed',
        since: new Date('2026-03-01T09:00').toISOString(),
        until: new Date('2026-03-01T11:00').toISOString(),
        limit: 50,
        offset: 0,
      },
    })
  )
})

it('refuses a tenant id that is not a UUID without querying the server again', async () => {
  render(<SystemLogsPage />)
  await screen.findByText('Backup upload failed')

  fireEvent.change(screen.getByLabelText('Tenant id'), { target: { value: 'nope' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Enter the tenant id as a UUID.')
  expect(mockGet).toHaveBeenCalledTimes(1)
})

it('clears the filters and returns to the unfiltered log', async () => {
  render(<SystemLogsPage />)
  await screen.findByText('Backup upload failed')

  fireEvent.change(screen.getByLabelText('Level'), { target: { value: 'warning' } })
  fireEvent.click(screen.getByRole('button', { name: 'Apply' }))
  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/system-logs', {
      params: { level: 'warning', limit: 50, offset: 0 },
    })
  )

  fireEvent.click(screen.getByRole('button', { name: 'Clear' }))
  await waitFor(() =>
    expect(mockGet).toHaveBeenLastCalledWith('/v1/platform/system-logs', { params: { limit: 50, offset: 0 } })
  )
  expect(screen.getByLabelText('Level')).toHaveValue('')
})

it('pages through the log fifty entries at a time', async () => {
  mockGet.mockImplementation((_url: string, config: { params: { offset: number } }) =>
    Promise.resolve(page([ERROR_ENTRY], 120, config.params.offset))
  )
  render(<SystemLogsPage />)

  expect(await screen.findByText('1–50 of 120')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Previous' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('51–100 of 120')).toBeInTheDocument()

  fireEvent.click(screen.getByRole('button', { name: 'Next' }))
  expect(await screen.findByText('101–120 of 120')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Next' })).toBeDisabled()

  fireEvent.click(screen.getByRole('button', { name: 'Previous' }))
  expect(await screen.findByText('51–100 of 120')).toBeInTheDocument()
})

it('reports a failed load with its reason, then with a fallback', async () => {
  mockGet.mockRejectedValueOnce({ response: { data: { detail: 'Not enough permissions' } } })
  const first = render(<SystemLogsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
  first.unmount()

  mockGet.mockRejectedValueOnce({})
  render(<SystemLogsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The system log could not be loaded.')
})
