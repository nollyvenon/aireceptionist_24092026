import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import AgentsPage from '@/app/dashboard/agents/page'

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

const agent = (overrides: Record<string, unknown> = {}) => ({
  id: 'a1',
  name: 'Front Desk',
  description: 'Greets callers',
  voice_id: 'v1',
  is_active: true,
  is_trained: true,
  ...overrides,
})

describe('AI agents page', () => {
  beforeEach(() => {
    mockGet.mockReset()
    mockPost.mockReset()
    mockRole = 'tenant_owner'
    jest.spyOn(console, 'error').mockImplementation(() => {})
  })

  afterEach(() => {
    jest.restoreAllMocks()
  })

  it('shows a loading message while agents are fetched', () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    render(<AgentsPage />)

    expect(screen.getByText('Loading agents...')).toBeInTheDocument()
  })

  it('shows the empty state when no agents exist', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<AgentsPage />)

    expect(await screen.findByText('No AI agents created yet')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/agents?page=1&page_size=50')
  })

  it('renders each agent with its active and trained status', async () => {
    mockGet.mockResolvedValue({
      data: {
        items: [
          agent(),
          agent({ id: 'a2', name: 'After Hours', description: undefined, is_active: false, is_trained: false }),
        ],
      },
    })
    render(<AgentsPage />)

    expect(await screen.findByText('Front Desk')).toBeInTheDocument()
    expect(screen.getByText('Greets callers')).toBeInTheDocument()
    expect(screen.getByText('No description')).toBeInTheDocument()
    expect(screen.getByText('Active')).toHaveClass('bg-green-100')
    expect(screen.getByText('Trained')).toHaveClass('bg-blue-100')
    expect(screen.getByText('Inactive')).toHaveClass('bg-gray-100')
    expect(screen.getByText('Training')).toHaveClass('bg-yellow-100')
  })

  it('creates an agent without blank fields, confirms, and reloads the list', async () => {
    mockGet.mockResolvedValueOnce({ data: { items: [] } }).mockResolvedValueOnce({ data: { items: [agent()] } })
    mockPost.mockResolvedValue({ data: {} })
    render(<AgentsPage />)
    await screen.findByText('No AI agents created yet')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: '  Front Desk  ' } })
    fireEvent.change(screen.getByLabelText('Greeting'), { target: { value: 'Hello' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save agent' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Agent created.')
    expect(mockPost).toHaveBeenCalledWith('/v1/agents', { name: '  Front Desk  ', greeting: 'Hello' })
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
    expect(await screen.findByText('Front Desk')).toBeInTheDocument()
  })

  it('shows the server detail when creating an agent fails', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockRejectedValue({ response: { data: { detail: 'Agent name already in use' } } })
    render(<AgentsPage />)
    await screen.findByText('No AI agents created yet')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Front Desk' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save agent' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Agent name already in use')
  })

  it('falls back to a default message when creating fails without detail', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockRejectedValue(new Error(''))
    render(<AgentsPage />)
    await screen.findByText('No AI agents created yet')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Front Desk' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save agent' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The agent could not be created.')
  })

  it('logs a failed load and still leaves the loading state', async () => {
    mockGet.mockRejectedValue(new Error('Network Error'))
    render(<AgentsPage />)

    expect(await screen.findByText('No AI agents created yet')).toBeInTheDocument()
    expect(console.error).toHaveBeenCalledWith('Failed to fetch agents:', expect.any(Error))
  })

  it('focuses the name field from the create button', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<AgentsPage />)
    await screen.findByText('No AI agents created yet')

    fireEvent.click(screen.getByRole('button', { name: '+ Create Agent' }))
    expect(screen.getByLabelText('Name')).toHaveFocus()
  })

  it('shows Edit only to roles that may configure agents', async () => {
    mockGet.mockResolvedValue({ data: { items: [agent()] } })
    render(<AgentsPage />)
    expect(await screen.findByRole('button', { name: 'Edit' })).toBeInTheDocument()

    mockRole = 'receptionist'
    const { unmount } = render(<AgentsPage />)
    expect(await within(document.body).findAllByText('Front Desk')).not.toHaveLength(0)
    expect(screen.getAllByRole('button', { name: 'Edit' })).toHaveLength(1)
    unmount()
  })

  it('hides the create form and actions from a read-only role', async () => {
    mockRole = 'viewer'
    mockGet.mockResolvedValue({ data: { items: [agent()] } })
    render(<AgentsPage />)

    expect(await screen.findByText('Front Desk')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Create Agent' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Save agent' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument()
  })
})
