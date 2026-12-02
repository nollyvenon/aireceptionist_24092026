import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import ResetPasswordPage from '@/app/auth/reset-password/page'
import AcceptInvitationPage from '@/app/auth/accept-invitation/page'
import VerifyEmailPage from '@/app/auth/verify-email/page'
import { errorDetail } from '@/lib/api'

const mockPush = jest.fn()
const mockPost = jest.fn()
let mockToken: string | null = 'tok-abcdefghijklmnopqrstuv'

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: mockPush, replace: jest.fn() }),
  useSearchParams: () => ({ get: (key: string) => (key === 'token' ? mockToken : null) }),
}))

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: { post: (...args: unknown[]) => mockPost(...args) },
  }
})

beforeEach(() => {
  mockPush.mockClear()
  mockPost.mockReset()
  mockToken = 'tok-abcdefghijklmnopqrstuv'
  localStorage.clear()
})

describe('reset password page', () => {
  it('sends the token from the link with the new password and returns to sign in', async () => {
    mockPost.mockResolvedValue({ status: 204 })
    render(<ResetPasswordPage />)

    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'BrandNewPass9' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Set new password' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/password/reset', {
      token: 'tok-abcdefghijklmnopqrstuv',
      new_password: 'BrandNewPass9',
    })
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/auth/login'))
  })

  it('shows the server message when the link has expired', async () => {
    mockPost.mockRejectedValue({ response: { data: { detail: 'Token is invalid or has expired' } } })
    render(<ResetPasswordPage />)

    fireEvent.change(screen.getByLabelText('New password'), { target: { value: 'BrandNewPass9' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Set new password' }))
    })

    expect(await screen.findByText('Token is invalid or has expired')).toBeInTheDocument()
    expect(mockPush).not.toHaveBeenCalled()
  })

  it('explains a missing token and does not submit', () => {
    mockToken = null
    render(<ResetPasswordPage />)

    expect(screen.getByText('This link is missing its token.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Set new password' })).toBeDisabled()
  })
})

describe('accept invitation page', () => {
  it('creates the account, keeps the session and opens the dashboard', async () => {
    mockPost.mockResolvedValue({ data: { access_token: 'access-1' } })
    render(<AcceptInvitationPage />)

    fireEvent.change(screen.getByLabelText('First name'), { target: { value: 'Ada' } })
    fireEvent.change(screen.getByLabelText('Last name'), { target: { value: 'Lovelace' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'BrandNewPass9' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Join workspace' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/invitations/accept', {
      token: 'tok-abcdefghijklmnopqrstuv',
      first_name: 'Ada',
      last_name: 'Lovelace',
      password: 'BrandNewPass9',
    })
    expect(localStorage.getItem('token')).toBe('access-1')
    await waitFor(() => expect(mockPush).toHaveBeenCalledWith('/dashboard'))
  })

  it('reports an invitation the server refuses', async () => {
    mockPost.mockRejectedValue({ response: { data: { detail: 'Token is invalid or has expired' } } })
    render(<AcceptInvitationPage />)

    fireEvent.change(screen.getByLabelText('First name'), { target: { value: 'Ada' } })
    fireEvent.change(screen.getByLabelText('Last name'), { target: { value: 'Lovelace' } })
    fireEvent.change(screen.getByLabelText('Password'), { target: { value: 'BrandNewPass9' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Join workspace' }))
    })

    expect(await screen.findByText('Token is invalid or has expired')).toBeInTheDocument()
    expect(localStorage.getItem('token')).toBeNull()
  })
})

describe('verify email page', () => {
  it('confirms the address from the link', async () => {
    mockPost.mockResolvedValue({ status: 204 })
    render(<VerifyEmailPage />)

    expect(await screen.findByText('Your email is verified. You can close this page.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/auth/verify-email', { token: 'tok-abcdefghijklmnopqrstuv' })
  })
})

describe('errorDetail', () => {
  it('prefers the server detail, then a network message, then the fallback', () => {
    expect(errorDetail({ response: { data: { detail: 'Nope' } } }, 'Fallback')).toBe('Nope')
    expect(errorDetail(new Error('Network Error'), 'Fallback')).toBe('Network Error')
    expect(errorDetail({ response: { data: {} } }, 'Fallback')).toBe('Fallback')
    expect(errorDetail(undefined, 'Fallback')).toBe('Fallback')
  })
})
