import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import DashboardLayout from '@/app/dashboard/layout'

const replace = jest.fn()
const push = jest.fn()
const mockLogoutPost = jest.fn().mockResolvedValue({ status: 204 })

jest.mock('next/navigation', () => ({
  useRouter: () => ({ replace, push }),
}))

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { post: (...args: unknown[]) => mockLogoutPost(...args) },
}))

describe('DashboardLayout', () => {
  const originalEnv = process.env

  beforeEach(() => {
    process.env = { ...originalEnv }
    delete process.env.NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE
    delete process.env.NEXT_PUBLIC_FEATURE_AUTOMATIONS
    delete process.env.NEXT_PUBLIC_FEATURE_ANALYTICS
    localStorage.clear()
    replace.mockClear()
    push.mockClear()
  })

  afterEach(() => {
    process.env = originalEnv
  })

  it('redirects to sign-in and renders nothing when no token is stored', async () => {
    render(
      <DashboardLayout>
        <p>protected content</p>
      </DashboardLayout>,
    )

    await waitFor(() => expect(replace).toHaveBeenCalledWith('/auth/login'))
    expect(screen.queryByText('protected content')).not.toBeInTheDocument()
  })

  it('renders children when a token is stored', async () => {
    localStorage.setItem('token', 'session-token')

    render(
      <DashboardLayout>
        <p>protected content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByText('protected content')).toBeInTheDocument()
    expect(replace).not.toHaveBeenCalled()
  })

  it('hides navigation entries for unfinished features by default', async () => {
    localStorage.setItem('token', 'session-token')

    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    await screen.findByText('content')
    expect(screen.getByText('Calls')).toBeInTheDocument()
    expect(screen.queryByText('Knowledge Base')).not.toBeInTheDocument()
    expect(screen.queryByText('Automations')).not.toBeInTheDocument()
    expect(screen.queryByText('Analytics')).not.toBeInTheDocument()
  })

  it('links the provider connections page from the navigation', async () => {
    localStorage.setItem('token', 'session-token')

    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    await screen.findByText('content')
    expect(screen.getByText('Providers').closest('a')).toHaveAttribute('href', '/dashboard/settings/providers')
  })

  it('shows a flagged navigation entry once its feature flag is enabled', async () => {
    localStorage.setItem('token', 'session-token')
    process.env.NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE = 'true'

    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    await screen.findByText('content')
    expect(screen.getByText('Knowledge Base')).toBeInTheDocument()
  })

  it('logout clears the stored token and returns to sign-in', async () => {
    localStorage.setItem('token', 'session-token')

    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    fireEvent.click(await screen.findByRole('button', { name: 'Logout' }))

    await waitFor(() => expect(localStorage.getItem('token')).toBeNull())
    expect(mockLogoutPost).toHaveBeenCalledWith('/v1/auth/logout')
    expect(push).toHaveBeenCalledWith('/auth/login')
  })

  it('still clears the token and leaves when the server cannot be reached', async () => {
    mockLogoutPost.mockRejectedValueOnce(new Error('Network Error'))
    localStorage.setItem('token', 'session-token')

    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    fireEvent.click(await screen.findByRole('button', { name: 'Logout' }))

    await waitFor(() => expect(push).toHaveBeenCalledWith('/auth/login'))
    expect(localStorage.getItem('token')).toBeNull()
  })
})
