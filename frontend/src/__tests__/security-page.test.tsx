import { fireEvent, render, screen } from '@testing-library/react'
import SecurityPage from '@/app/dashboard/settings/security/page'

const mockPost = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    default: { post: (...args: unknown[]) => mockPost(...args) },
    errorDetail: actual.errorDetail,
  }
})

const setup = {
  secret: 'JBSWY3DPEHPK3PXP',
  otpauth_uri: 'otpauth://totp/VoiceDesk:owner@example.com?secret=JBSWY3DPEHPK3PXP',
}

describe('Two-factor security page', () => {
  beforeEach(() => {
    mockPost.mockReset()
  })

  it('starts setup and shows the secret key and the authenticator URI', async () => {
    mockPost.mockResolvedValue({ data: setup })
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Set up with an authenticator app' }))

    expect(await screen.findByText(setup.secret)).toBeInTheDocument()
    expect(screen.getByText(setup.otpauth_uri)).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/auth/mfa/setup')
    expect(screen.getByRole('status')).toHaveTextContent('Add the key to your authenticator app')
    expect(screen.queryByRole('button', { name: 'Set up with an authenticator app' })).not.toBeInTheDocument()
  })

  it('shows the setup error from the server', async () => {
    mockPost.mockRejectedValue({ response: { data: { detail: 'Already enabled' } } })
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Set up with an authenticator app' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Already enabled')
  })

  it('falls back to a default setup error', async () => {
    mockPost.mockRejectedValue(new Error(''))
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Set up with an authenticator app' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Two-factor setup could not start.')
  })

  it('turns two-factor on with the entered code and clears the setup', async () => {
    mockPost.mockResolvedValueOnce({ data: setup }).mockResolvedValueOnce({ data: {} })
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Set up with an authenticator app' }))
    await screen.findByText(setup.secret)
    fireEvent.change(screen.getByLabelText('6-digit code'), { target: { value: '123456' } })
    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }))

    expect(await screen.findByText('Two-factor authentication is on.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenLastCalledWith('/v1/auth/mfa/enable', { code: '123456' })
    expect(screen.queryByText(setup.secret)).not.toBeInTheDocument()
    expect(screen.getByLabelText('6-digit code')).toHaveValue('')
  })

  it('shows an error when the code is not accepted on enable', async () => {
    mockPost.mockResolvedValueOnce({ data: setup }).mockRejectedValueOnce({ response: { data: { detail: 'Bad code' } } })
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Set up with an authenticator app' }))
    await screen.findByText(setup.secret)
    fireEvent.change(screen.getByLabelText('6-digit code'), { target: { value: '000000' } })
    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Bad code')
    expect(screen.getByText(setup.secret)).toBeInTheDocument()
  })

  it('turns two-factor off with the entered code', async () => {
    mockPost.mockResolvedValue({ data: {} })
    render(<SecurityPage />)

    fireEvent.change(screen.getByLabelText('6-digit code'), { target: { value: '654321' } })
    fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))

    expect(await screen.findByText('Two-factor authentication is off.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/auth/mfa/disable', { code: '654321' })
  })

  it('shows the server message when turning off fails with no detail', async () => {
    mockPost.mockRejectedValue(new Error(''))
    render(<SecurityPage />)

    fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('That code was not accepted.')
  })
})
