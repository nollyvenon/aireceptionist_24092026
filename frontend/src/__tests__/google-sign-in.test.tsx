import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import LoginPage from '@/app/auth/login/page'
import GoogleCompletePage from '@/app/auth/google/complete/page'
import GoogleSignInSetup from '@/app/dashboard/settings/google-sign-in-setup'

const mockGet = jest.fn()
const mockPut = jest.fn()
const mockReplace = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    API_BASE_URL: 'http://api.test/api',
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      put: (...args: unknown[]) => mockPut(...args),
      post: jest.fn(),
    },
  }
})

jest.mock('next/navigation', () => ({
  useRouter: () => ({ replace: mockReplace, push: jest.fn() }),
}))

beforeEach(() => {
  mockGet.mockReset()
  mockPut.mockReset()
  mockReplace.mockReset()
  localStorage.clear()
  window.history.replaceState(null, '', '/')
})

describe('login page Google sign-in', () => {
  it('offers Google when the server reports it is set up', async () => {
    mockGet.mockResolvedValue({ data: { enabled: true } })
    render(<LoginPage />)

    const link = await screen.findByRole('link', { name: 'Continue with Google' })
    expect(link).toHaveAttribute('href', 'http://api.test/api/v1/auth/google/start')
    expect(mockGet).toHaveBeenCalledWith('/v1/auth/google/status')
  })

  it('hides Google when it is not set up', async () => {
    mockGet.mockResolvedValue({ data: { enabled: false } })
    render(<LoginPage />)

    await waitFor(() => expect(mockGet).toHaveBeenCalled())
    expect(screen.queryByRole('link', { name: 'Continue with Google' })).not.toBeInTheDocument()
  })

  it('hides Google when the status check fails', async () => {
    mockGet.mockRejectedValue(new Error('network'))
    render(<LoginPage />)

    await waitFor(() => expect(mockGet).toHaveBeenCalled())
    expect(screen.queryByRole('link', { name: 'Continue with Google' })).not.toBeInTheDocument()
  })

  it('shows the reason a Google sign-in did not complete', async () => {
    window.history.replaceState(null, '', '/auth/login?google_error=Verify%20your%20email%20address')
    mockGet.mockResolvedValue({ data: { enabled: false } })
    render(<LoginPage />)

    expect(await screen.findByText('Verify your email address')).toBeInTheDocument()
  })
})

describe('Google completion page', () => {
  it('stores the access token, removes it from the address bar and opens the dashboard', async () => {
    window.history.replaceState(null, '', '/auth/google/complete#access_token=tok-123&refresh_token=r&expires_in=900')
    render(<GoogleCompletePage />)

    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith('/dashboard'))
    expect(localStorage.getItem('token')).toBe('tok-123')
    expect(window.location.hash).toBe('')
  })

  it('reports a failure when no token was returned', async () => {
    window.history.replaceState(null, '', '/auth/google/complete')
    render(<GoogleCompletePage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('The Google sign-in did not complete.')
    expect(localStorage.getItem('token')).toBeNull()
    expect(mockReplace).not.toHaveBeenCalled()
  })
})

describe('platform administrator Google setup card', () => {
  it('shows the saved client ID and that the secret is saved, never the secret itself', async () => {
    mockGet.mockResolvedValue({
      data: { configured: true, client_id: '123-abc.apps.googleusercontent.com', client_secret_set: true },
    })
    render(<GoogleSignInSetup />)

    const status = await screen.findByTestId('google-status')
    expect(status).toHaveTextContent('Client ID 123-abc.apps.googleusercontent.com')
    expect(status).toHaveTextContent('Client secret saved')
    expect(mockGet).toHaveBeenCalledWith('/v1/admin/platform/google-oauth')
  })

  it('saves both values and clears the secret field afterwards', async () => {
    mockGet.mockResolvedValue({ data: { configured: false, client_id: null, client_secret_set: false } })
    mockPut.mockResolvedValue({
      data: { configured: true, client_id: '123-abc.apps.googleusercontent.com', client_secret_set: true },
    })
    render(<GoogleSignInSetup />)
    await screen.findByTestId('google-status')

    fireEvent.change(screen.getByLabelText('Client ID'), { target: { value: '123-abc.apps.googleusercontent.com' } })
    fireEvent.change(screen.getByLabelText('Client secret'), { target: { value: 'GOCSPX-secret-value' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save Google Settings' }))
    })

    expect(mockPut).toHaveBeenCalledWith('/v1/admin/platform/google-oauth', {
      client_id: '123-abc.apps.googleusercontent.com',
      client_secret: 'GOCSPX-secret-value',
    })
    expect(await screen.findByText('Google sign-in settings saved.')).toBeInTheDocument()
    expect(screen.getByLabelText('Client secret')).toHaveValue('')
  })

  it('shows the server message when the save is refused', async () => {
    mockGet.mockResolvedValue({ data: { configured: false, client_id: null, client_secret_set: false } })
    mockPut.mockRejectedValue({
      response: { data: { detail: 'The client ID must end with .apps.googleusercontent.com, as Google issues it.' } },
    })
    render(<GoogleSignInSetup />)
    await screen.findByTestId('google-status')

    fireEvent.change(screen.getByLabelText('Client ID'), { target: { value: 'not-a-google-id' } })
    fireEvent.change(screen.getByLabelText('Client secret'), { target: { value: 'secret-value' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save Google Settings' }))
    })

    expect(await screen.findByRole('alert')).toHaveTextContent('must end with .apps.googleusercontent.com')
  })

  it('reports when the current settings cannot be loaded', async () => {
    mockGet.mockRejectedValue({ response: { data: { detail: 'The saved Google sign-in credentials cannot be read.' } } })
    render(<GoogleSignInSetup />)

    expect(await screen.findByRole('alert')).toHaveTextContent('cannot be read')
  })
})
