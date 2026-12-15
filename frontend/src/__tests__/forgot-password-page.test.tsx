import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import ForgotPasswordPage from '@/app/auth/forgot-password/page'

const mockPost = jest.fn()

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { post: (...args: unknown[]) => mockPost(...args) },
}))

describe('Forgot password page', () => {
  beforeEach(() => {
    mockPost.mockReset()
  })

  it('links back to sign in', () => {
    render(<ForgotPasswordPage />)

    expect(screen.getByRole('link', { name: 'Back to sign in' })).toHaveAttribute('href', '/auth/login')
  })

  it('posts the email and shows the server message', async () => {
    mockPost.mockResolvedValue({ data: { detail: 'If that account exists, a reset link is on its way.' } })
    render(<ForgotPasswordPage />)

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'owner@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reset link' }))

    expect(await screen.findByRole('status')).toHaveTextContent('If that account exists, a reset link is on its way.')
    expect(mockPost).toHaveBeenCalledWith('/v1/auth/password/forgot', { email: 'owner@example.com' })
  })

  it('disables the button while the request is in flight', async () => {
    let resolve: (value: unknown) => void = () => {}
    mockPost.mockReturnValue(new Promise(r => { resolve = r }))
    render(<ForgotPasswordPage />)

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'owner@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reset link' }))

    expect(await screen.findByRole('button', { name: 'Sending...' })).toBeDisabled()
    resolve({ data: { detail: 'done' } })
    await waitFor(() => expect(screen.getByRole('button', { name: 'Send reset link' })).toBeEnabled())
  })

  it('shows a retry message when the request fails', async () => {
    mockPost.mockRejectedValue(new Error('Network Error'))
    render(<ForgotPasswordPage />)

    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'owner@example.com' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reset link' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Something went wrong. Please try again.')
  })
})
