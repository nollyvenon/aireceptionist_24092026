import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import LoginPage from '@/app/auth/login/page'

const mockPush = jest.fn()
const mockLogin = jest.fn()

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: mockPush, replace: jest.fn() }),
}))

// next/link defers prefetch visibility to an idle callback that updates state outside React's act scope in jsdom.
jest.mock('next/link', () => {
  const { createElement } = require('react')
  return {
    __esModule: true,
    default: ({ href, children, ...rest }: { href: string; children?: unknown }) =>
      createElement('a', { href, ...rest }, children),
  }
})

jest.mock('@/hooks/useAuth', () => ({
  useAuth: () => ({ login: mockLogin }),
}))

// Submits inside act so every state update the submit causes is flushed before assertions run.
async function submitCredentials(email: string, password: string) {
  fireEvent.change(screen.getByLabelText('Email'), { target: { value: email } })
  fireEvent.change(screen.getByLabelText('Password'), { target: { value: password } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))
  })
}

describe('LoginPage', () => {
  beforeEach(() => {
    mockPush.mockClear()
    mockLogin.mockReset()
  })

  it('links to the registration page', () => {
    render(<LoginPage />)

    expect(screen.getByRole('link', { name: 'Sign up' })).toHaveAttribute('href', '/auth/register')
  })

  it('signs in with the entered credentials and opens the dashboard', async () => {
    mockLogin.mockResolvedValue({ access_token: 'session-token' })

    render(<LoginPage />)
    await submitCredentials('owner@acme.example.com', 'TestPassword123')

    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/dashboard'))
    expect(mockLogin).toHaveBeenCalledWith('owner@acme.example.com', 'TestPassword123')
  })

  it('shows the server error and stays on the page when sign-in fails', async () => {
    mockLogin.mockRejectedValue(new Error('Invalid email or password'))

    render(<LoginPage />)
    await submitCredentials('owner@acme.example.com', 'wrong-password')

    expect(await screen.findByText('Invalid email or password')).toBeInTheDocument()
    expect(mockPush).not.toHaveBeenCalled()
  })

  it('falls back to a generic message when the error carries none', async () => {
    mockLogin.mockRejectedValue(new Error(''))

    render(<LoginPage />)
    await submitCredentials('owner@acme.example.com', 'wrong-password')

    expect(await screen.findByText('Login failed')).toBeInTheDocument()
  })

  it('asks for the authenticator code when two-factor is enabled and sends it with the retry', async () => {
    mockLogin
      .mockRejectedValueOnce({ response: { data: { detail: 'Two-factor code required' } } })
      .mockResolvedValueOnce({ access_token: 'session-token' })

    render(<LoginPage />)
    await submitCredentials('owner@acme.example.com', 'TestPassword123')

    expect(await screen.findByText('Enter the 6-digit code from your authenticator app.')).toBeInTheDocument()
    expect(mockPush).not.toHaveBeenCalled()

    fireEvent.change(screen.getByLabelText('Two-factor code'), { target: { value: '123456' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Sign In' }))
    })

    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/dashboard'))
    expect(mockLogin).toHaveBeenLastCalledWith('owner@acme.example.com', 'TestPassword123', '123456')
  })

  it('disables the submit button while the request is pending', async () => {
    mockLogin.mockReturnValue(new Promise(() => undefined))

    render(<LoginPage />)
    await submitCredentials('owner@acme.example.com', 'TestPassword123')

    expect(await screen.findByRole('button', { name: 'Signing in...' })).toBeDisabled()
  })
})
