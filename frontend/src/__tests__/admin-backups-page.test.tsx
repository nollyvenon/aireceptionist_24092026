import { render, screen } from '@testing-library/react'
import BackupsPage from '@/app/admin/backups/page'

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

const SUCCESSFUL_RUN = {
  id: 'run-1',
  kind: 'database',
  status: 'succeeded',
  started_at: '2026-03-01T01:00:00',
  size_bytes: 5 * 1024 * 1024,
  location: 's3://voicedesk-backups/db-2026-03-01.dump',
  error_message: null,
}
const FAILED_RUN = {
  id: 'run-2',
  kind: 'database',
  status: 'failed',
  started_at: '2026-03-02T01:00:00',
  size_bytes: null,
  location: null,
  error_message: 'disk full',
}

function status(overrides: Record<string, unknown> = {}) {
  return {
    health: 'ok',
    max_age_hours: 26,
    kinds: [
      { kind: 'database', required: true, last_success_at: '2026-03-01T01:10:00', latest_run: SUCCESSFUL_RUN },
      { kind: 'files', required: false, last_success_at: null, latest_run: null },
    ],
    recent_runs: [
      SUCCESSFUL_RUN,
      { ...SUCCESSFUL_RUN, id: 'run-0', started_at: '2026-02-28T01:00:00', location: null, size_bytes: null },
    ],
    ...overrides,
  }
}

beforeEach(() => {
  mockGet.mockReset()
})

it('shows the overall health, each kind and the recent runs', async () => {
  mockGet.mockResolvedValue({ data: status() })

  render(<BackupsPage />)

  expect(await screen.findByTestId('backup-health')).toHaveTextContent('Healthy')
  expect(screen.getByText('Every required backup succeeded within the allowed age.')).toBeInTheDocument()
  expect(screen.getByText(/newer than 26 hours/)).toBeInTheDocument()
  expect(screen.getByText('Yes')).toBeInTheDocument()
  expect(screen.getByText('Only once reported')).toBeInTheDocument()
  expect(screen.getByText('Never')).toBeInTheDocument()
  expect(screen.getByText('None reported')).toBeInTheDocument()
  expect(screen.getByText(/succeeded ·/)).toBeInTheDocument()
  expect(screen.getByText('5.0 MB')).toBeInTheDocument()
  expect(screen.getByText('s3://voicedesk-backups/db-2026-03-01.dump')).toBeInTheDocument()
  expect(screen.getAllByText('succeeded')).toHaveLength(2)
  expect(screen.getAllByText('—')).toHaveLength(2)
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/backups')
})

it.each([
  ['stale', 'Stale', 'A required backup has no successful run within the allowed age.'],
  ['failing', 'Failing', 'The latest run of a backup failed. Check the system log for the error.'],
  ['unknown', 'No runs reported', 'No backup job has reported a run yet.'],
])('explains the %s state', async (health, label, detail) => {
  mockGet.mockResolvedValue({ data: status({ health }) })

  render(<BackupsPage />)

  expect(await screen.findByTestId('backup-health')).toHaveTextContent(label)
  expect(screen.getByText(detail)).toBeInTheDocument()
})

it('shows the error of a failed run, with a fallback when the run has no error text', async () => {
  mockGet.mockResolvedValue({
    data: status({
      health: 'failing',
      kinds: [{ kind: 'database', required: true, last_success_at: null, latest_run: FAILED_RUN }],
      recent_runs: [FAILED_RUN, { ...FAILED_RUN, id: 'run-3', kind: 'files', error_message: null }],
    }),
  })

  render(<BackupsPage />)

  expect(await screen.findByTestId('backup-health')).toHaveTextContent('Failing')
  expect(screen.getByText(/failed ·/)).toBeInTheDocument()
  expect(screen.getByText('disk full')).toBeInTheDocument()
  expect(screen.getByText('No error text')).toBeInTheDocument()
  expect(screen.getByText('Never')).toBeInTheDocument()
})

it('says when no runs have been reported', async () => {
  mockGet.mockResolvedValue({ data: status({ health: 'unknown', kinds: [], recent_runs: [] }) })

  render(<BackupsPage />)

  expect(await screen.findByText('No runs reported yet.')).toBeInTheDocument()
})

it('shows a loading line until the status arrives', () => {
  mockGet.mockReturnValue(new Promise(() => {}))

  render(<BackupsPage />)

  expect(screen.getByText('Loading backup status…')).toBeInTheDocument()
})

it('reports a failed load with its reason, then with a fallback', async () => {
  mockGet.mockRejectedValueOnce({ response: { data: { detail: 'Not enough permissions' } } })
  const first = render(<BackupsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
  first.unmount()

  mockGet.mockRejectedValueOnce({})
  render(<BackupsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The backup status could not be loaded.')
})
