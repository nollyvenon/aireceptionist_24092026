import { render, screen } from '@testing-library/react'
import CallsPage from '@/app/dashboard/calls/page'

const mockGet = jest.fn()

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { get: (...args: unknown[]) => mockGet(...args) },
}))

describe('Call history page', () => {
  beforeEach(() => {
    mockGet.mockReset()
    jest.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('shows a loading message while the calls are fetched', () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    render(<CallsPage />)

    expect(screen.getByText('Loading calls...')).toBeInTheDocument()
  })

  it('shows the empty state when there are no calls', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<CallsPage />)

    expect(await screen.findByText('No calls yet')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/calls?page=1&page_size=20')
  })

  it('renders one row per call with its status badge', async () => {
    mockGet.mockResolvedValue({
      data: {
        items: [
          {
            id: 'c1',
            from_number: '+15550001',
            to_number: '+15550002',
            status: 'completed',
            duration_seconds: 73,
            started_at: '2026-12-01T10:00:00Z',
          },
          {
            id: 'c2',
            from_number: '+15550003',
            to_number: '+15550004',
            status: 'missed',
            duration_seconds: 0,
            started_at: '2026-12-02T11:30:00Z',
          },
          {
            id: 'c3',
            from_number: '+15550005',
            to_number: '+15550006',
            status: 'in_progress',
            duration_seconds: 5,
            started_at: '2026-12-03T09:15:00Z',
          },
        ],
      },
    })
    render(<CallsPage />)

    expect(await screen.findByText('+15550001')).toBeInTheDocument()
    expect(screen.getByText('73s')).toBeInTheDocument()
    expect(screen.getByText('completed')).toHaveClass('bg-green-100')
    expect(screen.getByText('missed')).toHaveClass('bg-red-100')
    expect(screen.getByText('in_progress')).toHaveClass('bg-blue-100')
    expect(screen.getAllByRole('button', { name: 'View' })).toHaveLength(3)
  })

  it('treats a response without items as an empty list and logs a failed request', async () => {
    mockGet.mockResolvedValueOnce({ data: {} })
    const { unmount } = render(<CallsPage />)
    expect(await screen.findByText('No calls yet')).toBeInTheDocument()
    unmount()

    mockGet.mockRejectedValueOnce(new Error('Network Error'))
    render(<CallsPage />)
    expect(await screen.findByText('No calls yet')).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith('Failed to fetch calls:', expect.any(Error))
  })
})
