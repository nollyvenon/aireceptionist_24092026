import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import ContactsPage from '@/app/dashboard/contacts/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
let mockRole: string | null = 'tenant_owner'

jest.mock('next/link', () => ({
  __esModule: true,
  default: ({ href, children, ...rest }: { href: string; children: React.ReactNode }) => (
    <a href={href} {...rest}>{children}</a>
  ),
}))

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

const contact = (overrides: Record<string, unknown> = {}) => ({
  id: 'ct1',
  first_name: 'Ada',
  last_name: 'Lovelace',
  email: 'ada@example.com',
  phone: '+15550001',
  lead_status: 'qualified',
  created_at: '2026-12-01T10:00:00Z',
  ...overrides,
})

describe('Contacts page', () => {
  beforeEach(() => {
    mockGet.mockReset()
    mockPost.mockReset()
    mockRole = 'tenant_owner'
    jest.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('shows a loading message while contacts are fetched', () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    render(<ContactsPage />)

    expect(screen.getByText('Loading contacts...')).toBeInTheDocument()
  })

  it('shows the empty state when there are no contacts', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<ContactsPage />)

    expect(await screen.findByText('No contacts yet')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/contacts?page=1&page_size=50')
  })

  it('renders each contact with a link to its detail page', async () => {
    mockGet.mockResolvedValue({
      data: {
        items: [
          contact(),
          contact({ id: 'ct2', first_name: 'Alan', last_name: 'Turing', email: 'alan@example.com', lead_status: 'new' }),
          contact({ id: 'ct3', first_name: 'Grace', last_name: 'Hopper', email: 'grace@example.com', lead_status: '' }),
        ],
      },
    })
    render(<ContactsPage />)

    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()
    expect(screen.getByText('ada@example.com')).toBeInTheDocument()
    expect(screen.getByText('qualified')).toHaveClass('bg-green-100')
    expect(screen.getByText('new')).toHaveClass('bg-blue-100')
    expect(screen.getByText('unqualified')).toHaveClass('bg-gray-100')
    expect(screen.getAllByRole('link', { name: 'View' })[0]).toHaveAttribute('href', '/dashboard/contacts/ct1')
  })

  it('adds a contact without blank fields, confirms, and reloads the list', async () => {
    mockGet.mockResolvedValueOnce({ data: { items: [] } }).mockResolvedValueOnce({ data: { items: [contact()] } })
    mockPost.mockResolvedValue({ data: {} })
    render(<ContactsPage />)
    await screen.findByText('No contacts yet')

    fireEvent.change(screen.getByLabelText('First name'), { target: { value: 'Ada' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'ada@example.com' } })
    fireEvent.change(screen.getByLabelText('Phone'), { target: { value: '   ' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save contact' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Contact saved.')
    expect(mockPost).toHaveBeenCalledWith('/v1/contacts', { first_name: 'Ada', email: 'ada@example.com' })
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()
  })

  it('shows the server detail when saving fails', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockRejectedValue({ response: { data: { detail: 'Email already exists' } } })
    render(<ContactsPage />)
    await screen.findByText('No contacts yet')

    fireEvent.change(screen.getByLabelText('First name'), { target: { value: 'Ada' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save contact' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Email already exists')
  })

  it('logs a failed load and leaves the loading state', async () => {
    mockGet.mockRejectedValue(new Error('Network Error'))
    render(<ContactsPage />)

    expect(await screen.findByText('No contacts yet')).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith('Failed to fetch contacts:', expect.any(Error))
  })

  it('focuses the first name field from the add button', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<ContactsPage />)
    await screen.findByText('No contacts yet')

    fireEvent.click(screen.getByRole('button', { name: '+ Add Contact' }))
    expect(screen.getByLabelText('First name')).toHaveFocus()
  })

  it('hides the add form from a read-only role', async () => {
    mockRole = 'viewer'
    mockGet.mockResolvedValue({ data: { items: [contact()] } })
    render(<ContactsPage />)

    expect(await screen.findByText('Ada Lovelace')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Contact' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save contact' })).not.toBeInTheDocument()
  })
})
