import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import RegisterPage from '@/app/auth/register/page'

const push = jest.fn()
const mockPost = jest.fn()

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push }),
}))

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { post: (...args: unknown[]) => mockPost(...args) },
}))

function fillForm(overrides: Partial<Record<'password' | 'confirm', string>> = {}) {
  fireEvent.change(screen.getByPlaceholderText('John'), { target: { value: 'Ada' } })
  fireEvent.change(screen.getByPlaceholderText('Doe'), { target: { value: 'Lovelace' } })
  fireEvent.change(screen.getByPlaceholderText('you@example.com'), { target: { value: 'ada@example.com' } })
  fireEvent.change(screen.getByPlaceholderText('Your Company'), { target: { value: 'Analytical Co' } })
  fireEvent.change(screen.getByPlaceholderText('your-company'), { target: { value: 'analytical-co' } })
  const passwords = document.querySelectorAll<HTMLInputElement>('input[type="password"]')
  fireEvent.change(passwords[0], { target: { value: overrides.password ?? 'Engine2026x' } })
  fireEvent.change(passwords[1], { target: { value: overrides.confirm ?? 'Engine2026x' } })
}

describe('Register page', () => {
  beforeEach(() => {
    push.mockReset()
    mockPost.mockReset()
    localStorage.clear()
  })

  it('rejects mismatched passwords without calling the API', () => {
    render(<RegisterPage />)
    fillForm({ confirm: 'Different2026x' })

    fireEvent.click(screen.getByRole('button', { name: /create|sign up|register/i }))

    expect(screen.getByText('Passwords do not match')).toBeInTheDocument()
    expect(mockPost).not.toHaveBeenCalled()
  })

  it('creates the workspace, stores the token and opens the dashboard', async () => {
    mockPost.mockResolvedValue({ data: { access_token: 'new-token' } })
    render(<RegisterPage />)
    fillForm()

    fireEvent.click(screen.getByRole('button', { name: /create|sign up|register/i }))

    await waitFor(() => expect(push).toHaveBeenCalledWith('/dashboard'))
    expect(mockPost).toHaveBeenCalledWith('/v1/auth/register', {
      email: 'ada@example.com',
      password: 'Engine2026x',
      tenant_name: 'Analytical Co',
      tenant_slug: 'analytical-co',
      first_name: 'Ada',
      last_name: 'Lovelace',
    })
    expect(localStorage.getItem('token')).toBe('new-token')
  })

  it('shows the server detail when registration is refused', async () => {
    mockPost.mockRejectedValue({ response: { data: { detail: 'Slug already taken' } } })
    render(<RegisterPage />)
    fillForm()

    fireEvent.click(screen.getByRole('button', { name: /create|sign up|register/i }))

    expect(await screen.findByText('Slug already taken')).toBeInTheDocument()
    expect(push).not.toHaveBeenCalled()
  })

  it('falls back to a generic message when the failure has no detail', async () => {
    mockPost.mockRejectedValue(new Error('Network Error'))
    render(<RegisterPage />)
    fillForm()

    fireEvent.click(screen.getByRole('button', { name: /create|sign up|register/i }))

    expect(await screen.findByText('Registration failed')).toBeInTheDocument()
  })
})
