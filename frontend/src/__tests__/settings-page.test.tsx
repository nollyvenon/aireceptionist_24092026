import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import SettingsPage from '@/app/dashboard/settings/page'

const mockGet = jest.fn()
const mockPatch = jest.fn()
const mockPost = jest.fn()
const mockPut = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      post: (...args: unknown[]) => mockPost(...args),
      put: (...args: unknown[]) => mockPut(...args),
    },
  }
})

const profile = {
  name: 'Acme Dental',
  email: 'front-desk@acme.example.com',
  phone: '+15551234567',
  timezone: 'America/New_York',
}

const prices = [
  { plan: 'professional', amount_cents: 9900, currency: 'USD' },
  { plan: 'business', amount_cents: 19900, currency: 'USD' },
]

function routeGet(overrides: Record<string, unknown> = {}) {
  const routes: Record<string, unknown> = {
    '/v1/billing/subscription': { plan: 'starter' },
    '/v1/billing/plans': prices,
    '/v1/auth/me': { role: 'tenant_owner' },
    ...overrides,
  }
  return (url: string) => Promise.resolve({ data: url in routes ? routes[url] : profile })
}

const originalLocation = window.location

beforeEach(() => {
  mockGet.mockReset()
  mockPatch.mockReset()
  mockPost.mockReset()
  mockGet.mockImplementation(routeGet())
  window.confirm = jest.fn(() => true)
  // Stub navigation so Stripe redirects set a plain href instead of jsdom's unimplemented navigation.
  Object.defineProperty(window, 'location', {
    configurable: true,
    writable: true,
    value: { href: 'http://localhost/dashboard/settings', search: '' },
  })
})

afterEach(() => {
  Object.defineProperty(window, 'location', { configurable: true, writable: true, value: originalLocation })
})

it('loads the saved company details into the form', async () => {
  render(<SettingsPage />)

  expect(await screen.findByDisplayValue('Acme Dental')).toBeInTheDocument()
  expect(screen.getByDisplayValue('front-desk@acme.example.com')).toBeInTheDocument()
  expect(screen.getByDisplayValue('+15551234567')).toBeInTheDocument()
  expect(screen.getByLabelText('Timezone')).toHaveValue('America/New_York')
  expect(mockGet).toHaveBeenCalledWith('/v1/workspace')
})

it('saves the edited details to the API and confirms', async () => {
  mockPatch.mockResolvedValue({ data: { ...profile, name: 'Acme Dental Group' } })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.change(screen.getByLabelText('Company Name'), { target: { value: 'Acme Dental Group' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
  })

  expect(mockPatch).toHaveBeenCalledWith('/v1/workspace', {
    name: 'Acme Dental Group',
    email: 'front-desk@acme.example.com',
    phone: '+15551234567',
    timezone: 'America/New_York',
  })
  expect(await screen.findByText('Settings saved.')).toBeInTheDocument()
  expect(screen.getByDisplayValue('Acme Dental Group')).toBeInTheDocument()
})

it('shows the server message when a save is refused', async () => {
  mockPatch.mockRejectedValue({
    response: { data: { detail: 'That email is already used by another workspace' } },
  })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('That email is already used by another workspace')
  expect(screen.queryByText('Settings saved.')).not.toBeInTheDocument()
})

it('adds a phone number through the API and confirms', async () => {
  mockPost.mockResolvedValue({ data: {} })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: '+ Add Phone Number' }))
  fireEvent.change(screen.getByLabelText('Phone Number'), { target: { value: ' +15557654321 ' } })
  fireEvent.change(screen.getByLabelText('Country (optional)'), { target: { value: 'US' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Add Number' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/phone-numbers', { number: '+15557654321', country: 'US' })
  expect(await screen.findByText('Added +15557654321.')).toBeInTheDocument()
})

it('shows the server message when a phone number is refused', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'Phone number already added' } } })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: '+ Add Phone Number' }))
  fireEvent.change(screen.getByLabelText('Phone Number'), { target: { value: '+15557654321' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Add Number' }))
  })

  expect(await screen.findByText('Phone number already added')).toBeInTheDocument()
})

it('reports when the saved details cannot be loaded and keeps saving disabled', async () => {
  mockGet.mockImplementation((url: string) => {
    if (url === '/v1/billing/subscription') return Promise.resolve({ data: { plan: 'starter' } })
    if (url === '/v1/auth/me') return Promise.resolve({ data: { role: 'tenant_owner' } })
    return Promise.reject({ response: { data: {} } })
  })
  render(<SettingsPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your company details.')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Save Changes' })).toBeDisabled())
})

it('shows the current plan and a price-labelled choice for each paid plan', async () => {
  render(<SettingsPage />)

  expect(await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Choose Business · $199.00/mo' })).toBeInTheDocument()
  expect(screen.getByText('starter')).toBeInTheDocument()
})

it('offers only the other paid plans to a workspace already on one', async () => {
  mockGet.mockImplementation(routeGet({ '/v1/billing/subscription': { plan: 'business' } }))
  render(<SettingsPage />)

  expect(await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Choose Business/ })).not.toBeInTheDocument()
})

it('says paid plans are not available until an administrator sets a price', async () => {
  mockGet.mockImplementation(routeGet({ '/v1/billing/plans': [] }))
  render(<SettingsPage />)

  expect(await screen.findByText('Paid plans are not available yet.')).toBeInTheDocument()
})

it('redirects to Stripe checkout for a first purchase', async () => {
  mockPost.mockResolvedValue({ data: { url: 'https://checkout.stripe.test/session/cs_1', changed: false, plan: null } })
  render(<SettingsPage />)
  const button = await screen.findByRole('button', { name: 'Choose Business · $199.00/mo' })

  await act(async () => {
    fireEvent.click(button)
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/checkout', { plan: 'business' })
  expect(window.location.href).toBe('https://checkout.stripe.test/session/cs_1')
})

it('confirms an in-place plan change without leaving the page', async () => {
  mockPost.mockResolvedValue({ data: { url: null, changed: true, plan: 'professional' } })
  mockGet.mockImplementation(routeGet({ '/v1/billing/subscription': { plan: 'business' } }))
  render(<SettingsPage />)
  const button = await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })

  await act(async () => {
    fireEvent.click(button)
  })

  expect(await screen.findByText('Your plan is now professional.')).toBeInTheDocument()
})

it('shows the server message when a plan cannot be chosen', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'The price for the professional plan has not been set yet.' } } })
  render(<SettingsPage />)
  const button = await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })

  await act(async () => {
    fireEvent.click(button)
  })

  expect(await screen.findByText('The price for the professional plan has not been set yet.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Choose Professional · $99.00/mo' })).not.toBeDisabled()
})

it('opens the Stripe billing portal for invoices', async () => {
  mockPost.mockResolvedValue({ data: { url: 'https://billing.stripe.test/portal/p_1' } })
  render(<SettingsPage />)
  await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'View Invoices' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/portal')
  expect(window.location.href).toBe('https://billing.stripe.test/portal/p_1')
})

it('cancels a paid subscription after confirmation and says when it ends', async () => {
  mockPost.mockResolvedValue({ data: { status: 'cancellation_scheduled' } })
  mockGet.mockImplementation(routeGet({ '/v1/billing/subscription': { plan: 'professional' } }))
  render(<SettingsPage />)
  const cancel = await screen.findByRole('button', { name: 'Cancel Subscription' })

  await act(async () => {
    fireEvent.click(cancel)
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/cancel')
  expect(await screen.findByText('Your subscription will end at the close of the billing period.')).toBeInTheDocument()
})

it('does not offer cancellation to a workspace on the starter plan', async () => {
  render(<SettingsPage />)
  await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })

  expect(screen.queryByRole('button', { name: 'Cancel Subscription' })).not.toBeInTheDocument()
})

it('lets a platform administrator set a price', async () => {
  mockGet.mockImplementation(routeGet({ '/v1/auth/me': { role: 'super_admin' } }))
  mockPut.mockResolvedValue({ data: {} })
  render(<SettingsPage />)

  const input = await screen.findByLabelText(/professional \(\$99\.00\/mo\)/)
  fireEvent.change(input, { target: { value: '129' } })
  await act(async () => {
    fireEvent.click(screen.getAllByRole('button', { name: 'Save' })[0])
  })

  expect(mockPut).toHaveBeenCalledWith('/v1/billing/admin/plan-prices/professional', {
    amount_cents: 12900,
    currency: 'USD',
  })
  expect(await screen.findByText('Saved the professional price.')).toBeInTheDocument()
})

it('hides the price editor from everyone else', async () => {
  render(<SettingsPage />)
  await screen.findByRole('button', { name: 'Choose Professional · $99.00/mo' })

  expect(screen.queryByText(/Plan Prices \(platform administrator\)/)).not.toBeInTheDocument()
})

describe('settings role gating', () => {
  it('makes the company details read-only and hides save and phone changes from a viewer', async () => {
    mockGet.mockImplementation(routeGet({ '/v1/auth/me': { role: 'viewer' } }))
    render(<SettingsPage />)

    await waitFor(() => expect(screen.getByLabelText('Company Name')).toBeDisabled())
    expect(screen.queryByRole('button', { name: 'Save Changes' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Phone Number' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel Subscription' })).not.toBeInTheDocument()
  })

  it('does not let a receptionist change the workspace or cancel the subscription', async () => {
    mockGet.mockImplementation(routeGet({ '/v1/auth/me': { role: 'receptionist' }, '/v1/billing/subscription': { plan: 'professional' } }))
    render(<SettingsPage />)

    await waitFor(() => expect(screen.getByLabelText('Company Name')).toBeDisabled())
    expect(screen.queryByRole('button', { name: 'Save Changes' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: '+ Add Phone Number' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel Subscription' })).not.toBeInTheDocument()
  })

  it('lets a manager save settings and add a phone number but not cancel the subscription', async () => {
    mockGet.mockImplementation(routeGet({ '/v1/auth/me': { role: 'manager' }, '/v1/billing/subscription': { plan: 'professional' } }))
    render(<SettingsPage />)

    expect(await screen.findByRole('button', { name: 'Save Changes' })).toBeInTheDocument()
    expect(screen.getByLabelText('Company Name')).toBeEnabled()
    expect(screen.getByRole('button', { name: '+ Add Phone Number' })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Cancel Subscription' })).not.toBeInTheDocument()
  })

  it('lets the owner cancel a paid subscription', async () => {
    mockGet.mockImplementation(routeGet({ '/v1/billing/subscription': { plan: 'professional' } }))
    render(<SettingsPage />)

    expect(await screen.findByRole('button', { name: 'Cancel Subscription' })).toBeInTheDocument()
  })
})

it('hides the plan choices from a manager, who cannot change the plan', async () => {
  mockGet.mockImplementation(routeGet({ '/v1/auth/me': { role: 'manager' } }))
  render(<SettingsPage />)

  await waitFor(() => expect(screen.getByRole('button', { name: 'Save Changes' })).toBeInTheDocument())
  expect(screen.queryByRole('button', { name: 'Choose Professional · $99.00/mo' })).not.toBeInTheDocument()
})
