import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import AppointmentsPage from '@/app/dashboard/appointments/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
let mockRole: string | null = 'tenant_owner'

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
    errorDetail: actual.errorDetail,
  }
})

jest.mock('@/hooks/useCurrentUser', () => ({
  useCurrentUser: () => ({ role: mockRole }),
}))

const appointment = (overrides: Record<string, unknown> = {}) => ({
  id: 'ap1',
  title: 'Consultation',
  contact_id: 'ct1',
  start_time: '2026-12-20T09:00:00Z',
  end_time: '2026-12-20T09:30:00Z',
  status: 'scheduled',
  ...overrides,
})

const contact = { id: 'ct1', first_name: 'Ada', last_name: 'Lovelace' }

function mockLoad(appointments: unknown[], contacts: unknown[] = [contact]) {
  mockGet.mockImplementation((url: string) =>
    Promise.resolve({ data: { items: url.startsWith('/v1/appointments') ? appointments : contacts } }),
  )
}

describe('Appointments page', () => {
  beforeEach(() => {
    mockGet.mockReset()
    mockPost.mockReset()
    mockRole = 'tenant_owner'
    jest.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('shows a loading message while appointments are fetched', () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    render(<AppointmentsPage />)

    expect(screen.getByText('Loading appointments...')).toBeInTheDocument()
  })

  it('shows the empty state when there are no appointments', async () => {
    mockLoad([])
    render(<AppointmentsPage />)

    expect(await screen.findByText('No appointments')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/appointments?page=1&page_size=50')
    expect(mockGet).toHaveBeenCalledWith('/v1/contacts?page=1&page_size=100')
  })

  it('renders each appointment with its status', async () => {
    mockLoad([
      appointment(),
      appointment({ id: 'ap2', title: 'Follow-up', status: 'completed' }),
      appointment({ id: 'ap3', title: 'Reschedule', status: 'cancelled' }),
    ])
    render(<AppointmentsPage />)

    expect(await screen.findByText('Consultation')).toBeInTheDocument()
    expect(screen.getByText('scheduled')).toHaveClass('bg-blue-100')
    expect(screen.getByText('completed')).toHaveClass('bg-green-100')
    expect(screen.getByText('cancelled')).toHaveClass('bg-gray-100')
    expect(screen.getAllByRole('button', { name: 'Edit' })).toHaveLength(3)
  })

  it('books an appointment with ISO times and omits a blank note', async () => {
    mockLoad([])
    mockPost.mockResolvedValue({ data: {} })
    render(<AppointmentsPage />)
    await screen.findByText('No appointments')

    fireEvent.change(screen.getByLabelText('Contact'), { target: { value: 'ct1' } })
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Consultation' } })
    fireEvent.change(screen.getByLabelText('Starts'), { target: { value: '2026-12-20T09:00' } })
    fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2026-12-20T09:30' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save appointment' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Appointment booked.')
    const body = mockPost.mock.calls[0][1]
    expect(mockPost.mock.calls[0][0]).toBe('/v1/appointments')
    expect(body).toEqual({
      contact_id: 'ct1',
      title: 'Consultation',
      start_time: new Date('2026-12-20T09:00').toISOString(),
      end_time: new Date('2026-12-20T09:30').toISOString(),
    })
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(4))
  })

  it('sends the trimmed note when one is entered', async () => {
    mockLoad([])
    mockPost.mockResolvedValue({ data: {} })
    render(<AppointmentsPage />)
    await screen.findByText('No appointments')

    fireEvent.change(screen.getByLabelText('Contact'), { target: { value: 'ct1' } })
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Consultation' } })
    fireEvent.change(screen.getByLabelText('Notes'), { target: { value: '  bring files  ' } })
    fireEvent.change(screen.getByLabelText('Starts'), { target: { value: '2026-12-20T09:00' } })
    fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2026-12-20T09:30' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save appointment' }))

    await screen.findByRole('status')
    expect(mockPost.mock.calls[0][1]).toMatchObject({ description: 'bring files' })
  })

  it('shows the server detail when booking fails', async () => {
    mockLoad([])
    mockPost.mockRejectedValue({ response: { data: { detail: 'Slot already taken' } } })
    render(<AppointmentsPage />)
    await screen.findByText('No appointments')

    fireEvent.change(screen.getByLabelText('Contact'), { target: { value: 'ct1' } })
    fireEvent.change(screen.getByLabelText('Title'), { target: { value: 'Consultation' } })
    fireEvent.change(screen.getByLabelText('Starts'), { target: { value: '2026-12-20T09:00' } })
    fireEvent.change(screen.getByLabelText('Ends'), { target: { value: '2026-12-20T09:30' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save appointment' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Slot already taken')
  })

  it('logs a failed load and leaves the loading state', async () => {
    mockGet.mockRejectedValue(new Error('Network Error'))
    render(<AppointmentsPage />)

    expect(await screen.findByText('No appointments')).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith('Failed to fetch appointments:', expect.any(Error))
  })

  it('focuses the title field from the new appointment button', async () => {
    mockLoad([])
    render(<AppointmentsPage />)
    await screen.findByText('No appointments')

    fireEvent.click(screen.getByRole('button', { name: '+ New Appointment' }))
    expect(screen.getByLabelText('Title')).toHaveFocus()
  })

  it('hides booking controls from a read-only role', async () => {
    mockRole = 'viewer'
    mockLoad([appointment()])
    render(<AppointmentsPage />)

    expect(await screen.findByText('Consultation')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ New Appointment' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save appointment' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument()
  })
})
