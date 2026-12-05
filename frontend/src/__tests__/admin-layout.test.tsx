import { render, screen, waitFor } from '@testing-library/react'
import AdminLayout from '@/app/admin/layout'
import AdminIndexPage from '@/app/admin/page'

const mockGet = jest.fn()
const mockReplace = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: { get: (...args: unknown[]) => mockGet(...args) },
  }
})

jest.mock('next/navigation', () => ({
  useRouter: () => ({ replace: mockReplace, push: jest.fn() }),
}))

beforeEach(() => {
  mockGet.mockReset()
  mockReplace.mockReset()
  localStorage.clear()
})

describe('AdminLayout', () => {
  it('sends a visitor without a token to sign in', () => {
    render(<AdminLayout><p>secret</p></AdminLayout>)

    expect(mockReplace).toHaveBeenCalledWith('/auth/login')
    expect(mockGet).not.toHaveBeenCalled()
    expect(screen.queryByText('secret')).not.toBeInTheDocument()
  })

  it('shows the console and its navigation to a platform administrator', async () => {
    localStorage.setItem('token', 'tok')
    mockGet.mockResolvedValue({ data: { role: 'super_admin' } })

    render(<AdminLayout><p>console body</p></AdminLayout>)

    expect(screen.getByText('Checking access…')).toBeInTheDocument()
    expect(await screen.findByText('console body')).toBeInTheDocument()
    const nav = screen.getByRole('navigation', { name: 'Platform console' })
    for (const label of ['Tenants', 'Plans', 'Feature flags', 'System logs', 'Audit trail', 'Backups']) {
      expect(nav).toHaveTextContent(label)
    }
    expect(mockGet).toHaveBeenCalledWith('/v1/auth/me')
  })

  it('refuses a tenant member and links back to the workspace', async () => {
    localStorage.setItem('token', 'tok')
    mockGet.mockResolvedValue({ data: { role: 'tenant_owner' } })

    render(<AdminLayout><p>console body</p></AdminLayout>)

    expect(await screen.findByRole('alert')).toHaveTextContent('VoiceDesk platform administrators')
    expect(screen.queryByText('console body')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to your workspace' })).toHaveAttribute('href', '/dashboard')
  })

  it('shows the server message when access cannot be confirmed', async () => {
    localStorage.setItem('token', 'tok')
    mockGet.mockRejectedValue({ response: { data: { detail: 'Two-factor authentication must be enabled' } } })

    render(<AdminLayout><p>console body</p></AdminLayout>)

    expect(await screen.findByRole('alert')).toHaveTextContent('Two-factor authentication must be enabled')
  })

  it('falls back to a generic message when the failure has no detail', async () => {
    localStorage.setItem('token', 'tok')
    mockGet.mockRejectedValue({})

    render(<AdminLayout><p>console body</p></AdminLayout>)

    expect(await screen.findByRole('alert')).toHaveTextContent('Your access to the platform console could not be confirmed.')
  })
})

describe('AdminIndexPage', () => {
  it('moves to the tenants list', async () => {
    render(<AdminIndexPage />)

    await waitFor(() => expect(mockReplace).toHaveBeenCalledWith('/admin/tenants'))
  })
})
