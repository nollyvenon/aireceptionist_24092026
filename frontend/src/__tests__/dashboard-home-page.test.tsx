import { render, screen } from '@testing-library/react'
import Dashboard from '@/app/dashboard/page'

const mockGet = jest.fn()

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { get: (...args: unknown[]) => mockGet(...args) },
}))

describe('Dashboard home page', () => {
  beforeEach(() => {
    mockGet.mockReset()
    jest.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('shows a loading state until the analytics overview has loaded', () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    render(<Dashboard />)

    expect(screen.getByText('Loading...')).toBeInTheDocument()
    expect(screen.queryByRole('heading', { name: 'Dashboard' })).not.toBeInTheDocument()
  })

  it('renders the KPI values from the analytics overview', async () => {
    mockGet.mockResolvedValue({
      data: {
        total_calls: 42,
        answered_calls: 40,
        missed_calls: 2,
        answer_rate: 95.238,
        appointments_booked: 7,
        qualified_leads: 11,
        conversion_rate: 0.2,
      },
    })
    render(<Dashboard />)

    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/analytics/overview')
    expect(screen.getByText('42')).toBeInTheDocument()
    expect(screen.getByText('95.2%')).toBeInTheDocument()
    expect(screen.getByText('7')).toBeInTheDocument()
    expect(screen.getByText('11')).toBeInTheDocument()
  })

  it('shows zero values and logs the failure when the overview request fails', async () => {
    mockGet.mockRejectedValue(new Error('Network Error'))
    render(<Dashboard />)

    expect(await screen.findByRole('heading', { name: 'Dashboard' })).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith('Failed to fetch analytics:', expect.any(Error))
    expect(screen.getByText('0%')).toBeInTheDocument()
    expect(screen.getAllByText('0')).toHaveLength(3)
  })

  it('shows the empty placeholders for recent calls and appointments', async () => {
    mockGet.mockResolvedValue({ data: {} })
    render(<Dashboard />)

    expect(await screen.findByText('No calls yet')).toBeInTheDocument()
    expect(screen.getByText('No upcoming appointments')).toBeInTheDocument()
  })
})
