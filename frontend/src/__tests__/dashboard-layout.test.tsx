import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import DashboardLayout from '@/app/dashboard/layout'

const replace = jest.fn()
const push = jest.fn()
const mockLogoutPost = jest.fn().mockResolvedValue({ status: 204 })
const mockMeGet = jest.fn(() => Promise.resolve({ data: { role: 'tenant_owner' } }))
let mockPathname = '/dashboard'

jest.mock('next/navigation', () => ({
  useRouter: () => ({ replace, push }),
  usePathname: () => mockPathname,
}))

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: {
    post: (...args: unknown[]) => mockLogoutPost(...args),
    get: () => mockMeGet(),
  },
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
    expect((await screen.findByText('Providers')).closest('a')).toHaveAttribute('href', '/dashboard/settings/providers')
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

describe('DashboardLayout feature route guard', () => {
  const originalEnv = process.env

  beforeEach(() => {
    process.env = { ...originalEnv }
    delete process.env.NEXT_PUBLIC_FEATURE_KNOWLEDGE_BASE
    delete process.env.NEXT_PUBLIC_FEATURE_CRM
    delete process.env.NEXT_PUBLIC_FEATURE_MESSAGING
    localStorage.clear()
    localStorage.setItem('token', 'session-token')
    mockPathname = '/dashboard'
    mockMeGet.mockImplementation(() => Promise.resolve({ data: { role: 'tenant_owner' } }))
  })

  afterEach(() => {
    process.env = originalEnv
    mockPathname = '/dashboard'
  })

  it('shows a not-enabled notice instead of a disabled page and does not render its children', async () => {
    mockPathname = '/dashboard/leads'

    render(
      <DashboardLayout>
        <p>leads page content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByTestId('feature-disabled')).toBeInTheDocument()
    expect(screen.getByRole('heading', { name: 'This feature is not enabled' })).toBeInTheDocument()
    expect(screen.queryByText('leads page content')).not.toBeInTheDocument()
    expect(screen.getByRole('link', { name: 'Back to dashboard' })).toHaveAttribute('href', '/dashboard')
  })

  it('guards nested routes under a disabled feature', async () => {
    mockPathname = '/dashboard/inbox/conversation-123'

    render(
      <DashboardLayout>
        <p>conversation content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByTestId('feature-disabled')).toBeInTheDocument()
    expect(screen.queryByText('conversation content')).not.toBeInTheDocument()
  })

  it('renders the page when its feature flag is enabled', async () => {
    mockPathname = '/dashboard/leads'
    process.env.NEXT_PUBLIC_FEATURE_CRM = 'true'

    render(
      <DashboardLayout>
        <p>leads page content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByText('leads page content')).toBeInTheDocument()
    expect(screen.queryByTestId('feature-disabled')).not.toBeInTheDocument()
  })

  it('renders always-available routes regardless of flags', async () => {
    mockPathname = '/dashboard/contacts'

    render(
      <DashboardLayout>
        <p>contacts page content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByText('contacts page content')).toBeInTheDocument()
    expect(screen.queryByTestId('feature-disabled')).not.toBeInTheDocument()
  })

  it('does not block a route that only shares a prefix with a gated one', async () => {
    mockPathname = '/dashboard/leadership'

    render(
      <DashboardLayout>
        <p>other page content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByText('other page content')).toBeInTheDocument()
    expect(screen.queryByTestId('feature-disabled')).not.toBeInTheDocument()
  })
})

describe('DashboardLayout role-based navigation', () => {
  beforeEach(() => {
    localStorage.clear()
    localStorage.setItem('token', 'session-token')
    mockMeGet.mockImplementation(() => Promise.resolve({ data: { role: 'tenant_owner' } }))
  })

  it('shows team and provider administration to an owner', async () => {
    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    expect(await screen.findByText('Team')).toBeInTheDocument()
    expect(screen.getByText('Providers')).toBeInTheDocument()
  })

  it('hides team and provider administration from a viewer', async () => {
    mockMeGet.mockImplementation(() => Promise.resolve({ data: { role: 'viewer' } }))
    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    await screen.findByText('content')
    await waitFor(() => expect(mockMeGet).toHaveBeenCalled())
    expect(screen.queryByText('Team')).not.toBeInTheDocument()
    expect(screen.queryByText('Providers')).not.toBeInTheDocument()
    expect(screen.getByText('Contacts')).toBeInTheDocument()
  })

  it('hides team and provider administration when the role lookup fails', async () => {
    mockMeGet.mockImplementation(() => Promise.reject(new Error('network down')))
    render(
      <DashboardLayout>
        <p>content</p>
      </DashboardLayout>,
    )

    await screen.findByText('content')
    await waitFor(() => expect(mockMeGet).toHaveBeenCalled())
    expect(screen.queryByText('Team')).not.toBeInTheDocument()
    expect(screen.queryByText('Providers')).not.toBeInTheDocument()
  })
})
