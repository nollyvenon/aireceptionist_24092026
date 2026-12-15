import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import AIDraftsSetup from '@/app/dashboard/settings/ai-drafts-setup'

const mockGet = jest.fn()
const mockPut = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      put: (...args: unknown[]) => mockPut(...args),
    },
  }
})

beforeEach(() => {
  mockGet.mockReset()
  mockPut.mockReset()
})

describe('AIDraftsSetup', () => {
  it('shows the environment default until an administrator saves a choice', async () => {
    mockGet.mockResolvedValue({ data: { enabled: false, source: 'environment_default' } })
    render(<AIDraftsSetup />)
    expect(await screen.findByTestId('ai-drafts-status')).toHaveTextContent('AI drafting is off.')
    expect(screen.getByTestId('ai-drafts-status')).toHaveTextContent('server default applies')
    expect(screen.getByRole('button', { name: 'Switch AI drafting on' })).toBeEnabled()
  })

  it('switches drafting on and reports the change', async () => {
    mockGet.mockResolvedValue({ data: { enabled: false, source: 'environment_default' } })
    mockPut.mockResolvedValue({ data: { enabled: true, source: 'admin_panel' } })
    render(<AIDraftsSetup />)
    fireEvent.click(await screen.findByRole('button', { name: 'Switch AI drafting on' }))
    await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/v1/admin/platform/ai-drafts', { enabled: true }))
    expect(await screen.findByText('AI drafting is switched on.')).toBeInTheDocument()
    expect(screen.getByTestId('ai-drafts-status')).toHaveTextContent('Set by a platform administrator.')
    expect(screen.getByRole('button', { name: 'Switch AI drafting off' })).toBeInTheDocument()
  })

  it('switches drafting off from the saved on state', async () => {
    mockGet.mockResolvedValue({ data: { enabled: true, source: 'admin_panel' } })
    mockPut.mockResolvedValue({ data: { enabled: false, source: 'admin_panel' } })
    render(<AIDraftsSetup />)
    fireEvent.click(await screen.findByRole('button', { name: 'Switch AI drafting off' }))
    await waitFor(() => expect(mockPut).toHaveBeenCalledWith('/v1/admin/platform/ai-drafts', { enabled: false }))
    expect(await screen.findByText('AI drafting is switched off.')).toBeInTheDocument()
  })

  it('shows the server message when the change is refused', async () => {
    mockGet.mockResolvedValue({ data: { enabled: false, source: 'environment_default' } })
    mockPut.mockRejectedValue({ response: { data: { detail: 'Stored switch unreadable.' } } })
    render(<AIDraftsSetup />)
    fireEvent.click(await screen.findByRole('button', { name: 'Switch AI drafting on' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Stored switch unreadable.')
  })

  it('shows a fallback message when the status cannot be loaded', async () => {
    mockGet.mockRejectedValue({})
    render(<AIDraftsSetup />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load the AI drafting switch.')
    expect(screen.queryByRole('button')).not.toBeInTheDocument()
  })

  it('shows a fallback message when a change fails without detail', async () => {
    mockGet.mockResolvedValue({ data: { enabled: false, source: 'environment_default' } })
    mockPut.mockRejectedValue({})
    render(<AIDraftsSetup />)
    fireEvent.click(await screen.findByRole('button', { name: 'Switch AI drafting on' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('Could not change the AI drafting switch.')
  })
})
