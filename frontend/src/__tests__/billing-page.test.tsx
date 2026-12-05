import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import BillingPage from '@/app/dashboard/billing/page'
import { redirectTo } from '@/lib/billing'

const mockGet = jest.fn()
const mockPost = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
  }
})

jest.mock('@/lib/billing', () => {
  const actual = jest.requireActual('@/lib/billing')
  return { __esModule: true, ...actual, redirectTo: jest.fn() }
})

const FAIL = Symbol('fail')
const failing = (error: unknown) => ({ [FAIL]: error })

const plans = [
  {
    key: 'starter', name: 'Starter', monthly_price_cents: 0, currency: 'usd',
    calls_per_month: 500, minutes_per_month: 1500, seats: 3, sms_per_month: 0, storage_gb: 1,
    features: [], self_serve: false, available: false,
  },
  {
    key: 'professional', name: 'Professional', monthly_price_cents: 14900, currency: 'usd',
    calls_per_month: 3000, minutes_per_month: 12000, seats: 10, sms_per_month: 500, storage_gb: 10,
    features: ['outbound_calls', 'call_recording', 'knowledge_base', 'messaging'], self_serve: true, available: true,
  },
  {
    key: 'business', name: 'Business', monthly_price_cents: 49900, currency: 'usd',
    calls_per_month: 15000, minutes_per_month: 60000, seats: 50, sms_per_month: 2000, storage_gb: 50,
    features: ['outbound_calls', 'call_recording', 'knowledge_base', 'messaging', 'crm'], self_serve: true, available: true,
  },
  {
    key: 'enterprise', name: 'Enterprise', monthly_price_cents: 199900, currency: 'usd',
    calls_per_month: null, minutes_per_month: null, seats: null, sms_per_month: null, storage_gb: null,
    features: ['sso'], self_serve: true, available: false,
  },
]

const catalogue = { current_plan: 'professional', billing_configured: true, plans }

const paidSubscription = {
  plan: 'professional',
  status: 'active',
  billing_cycle_start: '2026-11-30T12:00:00',
  billing_cycle_end: '2026-12-31T12:00:00',
  amount_monthly: 149,
  stripe_subscription_id: 'sub_1',
  cancel_at_period_end: false,
}

const starterSubscription = {
  plan: 'starter',
  status: 'cancelled',
  billing_cycle_start: null,
  billing_cycle_end: null,
  amount_monthly: null,
  stripe_subscription_id: null,
  cancel_at_period_end: false,
}

const usage = {
  plan: 'professional',
  period_start: '2026-11-30T12:00:00',
  period_end: '2026-12-31T12:00:00',
  calls_this_month: 40,
  calls_limit: 3000,
  minutes_this_month: 12.5,
  minutes_limit: 12000,
  seats_used: 2,
  seats_limit: 10,
  sms_sent: 2,
  sms_limit: 500,
  storage_gb: 0.5,
  storage_limit: 10,
}

const invoice = {
  id: 'in_1',
  number: 'INV-0001',
  status: 'paid',
  currency: 'usd',
  amount_due_cents: 14900,
  amount_paid_cents: 14900,
  issued_at: '2026-11-01T12:00:00',
  hosted_invoice_url: 'https://invoice.stripe.test/in_1',
  invoice_pdf_url: null,
}

const defaults: Record<string, unknown> = {
  '/v1/billing/subscription': paidSubscription,
  '/v1/billing/usage': usage,
  '/v1/billing/plans': catalogue,
  '/v1/billing/invoices': [invoice],
}

function serve(overrides: Record<string, unknown> = {}) {
  const responses = { ...defaults, ...overrides }
  mockGet.mockImplementation((url: string) => {
    const value = responses[url]
    if (value && typeof value === 'object' && FAIL in value) {
      return Promise.reject((value as Record<symbol, unknown>)[FAIL])
    }
    return Promise.resolve({ data: value })
  })
}

async function renderPage() {
  render(<BillingPage />)
  await screen.findByText('Usage this period')
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  ;(redirectTo as jest.Mock).mockClear()
  serve()
})

afterEach(() => {
  jest.restoreAllMocks()
  window.history.pushState({}, '', '/')
})

it('shows a loading state, then the current plan with its renewal date and price', async () => {
  render(<BillingPage />)
  expect(screen.getByText('Loading billing…')).toBeInTheDocument()

  await screen.findByText('Usage this period')
  expect(screen.getByText(/\$149\.00 per month/)).toBeInTheDocument()
  expect(screen.getByText('Renews on Dec 31, 2026')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Current plan' })).toBeDisabled()
})

it('shows the server reason when billing cannot be loaded', async () => {
  serve({ '/v1/billing/plans': failing({ response: { data: { detail: 'Billing is unavailable for this workspace' } } }) })
  render(<BillingPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Billing is unavailable for this workspace')
  expect(screen.queryByText('Usage this period')).not.toBeInTheDocument()
})

it('falls back to a generic message when loading fails without a reason', async () => {
  serve({ '/v1/billing/subscription': failing({}) })
  render(<BillingPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Billing could not be loaded.')
})

it('confirms a successful checkout from the URL', async () => {
  window.history.pushState({}, '', '/dashboard/billing?checkout=success')
  await renderPage()

  expect(screen.getByText('Payment received. Your plan updates once Stripe confirms it.')).toBeInTheDocument()
})

it('explains a cancelled checkout from the URL', async () => {
  window.history.pushState({}, '', '/dashboard/billing?checkout=cancelled')
  await renderPage()

  expect(screen.getByText('Checkout was cancelled. Your plan has not changed.')).toBeInTheDocument()
})

it('warns that billing is not set up and keeps plan changes disabled', async () => {
  // With billing not configured the server reports no plan as available to buy.
  const unconfigured = {
    ...catalogue,
    billing_configured: false,
    plans: plans.map((plan) => ({ ...plan, available: false })),
  }
  serve({ '/v1/billing/plans': unconfigured })
  await renderPage()

  expect(screen.getByText(/Billing is not set up on this platform yet/)).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Manage payment method/ })).not.toBeInTheDocument()
  expect(screen.getAllByRole('button', { name: 'Not available yet' })).toHaveLength(2)
})

it('shows a free starter account with no portal or cancel controls', async () => {
  serve({ '/v1/billing/subscription': { ...starterSubscription, plan: '' }, '/v1/billing/usage': { ...usage, plan: 'starter' } })
  await renderPage()

  expect(screen.getByText(/· Free/)).toBeInTheDocument()
  expect(screen.queryByText(/Renews on/)).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: /Manage payment method/ })).not.toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Cancel subscription' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Choose Professional' })).toBeEnabled()
})

it('shows an account with a cancellation scheduled as ending, with no cancel button', async () => {
  serve({ '/v1/billing/subscription': { ...paidSubscription, cancel_at_period_end: true } })
  await renderPage()

  expect(screen.getByText('Ends on Dec 31, 2026')).toBeInTheDocument()
  expect(screen.queryByRole('button', { name: 'Cancel subscription' })).not.toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Manage payment method and invoices' })).toBeEnabled()
})

it('reports unlimited allowances and zero allowances clearly on the usage meters', async () => {
  serve({ '/v1/billing/usage': { ...usage, calls_limit: null, sms_limit: 0, sms_sent: 2 } })
  await renderPage()

  expect(screen.getByText('40 · unlimited')).toBeInTheDocument()
  expect(screen.getByText('12.5 of 12000')).toBeInTheDocument()
  expect(screen.getByRole('progressbar', { name: 'Seats' })).toHaveAttribute('aria-valuenow', '20')
  expect(screen.getByRole('progressbar', { name: 'Texts sent' })).toHaveAttribute('aria-valuenow', '100')
  expect(screen.getByRole('progressbar', { name: 'Calls' })).toHaveAttribute('aria-valuenow', '0')
})

it('names an unknown current plan by its key and prices it from the subscription', async () => {
  serve({ '/v1/billing/subscription': { ...paidSubscription, plan: 'legacy', amount_monthly: 49, billing_cycle_end: null } })
  await renderPage()

  expect(screen.getByText('legacy')).toBeInTheDocument()
  expect(screen.getByText(/\$49\.00 per month/)).toBeInTheDocument()
  expect(screen.queryByText(/Renews on/)).not.toBeInTheDocument()
})

it('describes each plan with its price, limits and features, and reads a missing cap as unlimited', async () => {
  await renderPage()

  expect(screen.getByText('Free')).toBeInTheDocument()
  expect(screen.getByText('Inbound calls')).toBeInTheDocument()
  expect(screen.getByText('CRM')).toBeInTheDocument()
  expect(screen.getByText('sso')).toBeInTheDocument()
  expect(screen.getByText('Calls per month: 15,000')).toBeInTheDocument()
  expect(screen.getAllByText(/^Calls per month: Unlimited$/)).toHaveLength(1)
  expect(screen.getAllByText(/^Seats: Unlimited$/)).toHaveLength(1)
})

it('opens Stripe checkout when a free account chooses a paid plan', async () => {
  serve({ '/v1/billing/subscription': starterSubscription, '/v1/billing/usage': { ...usage, plan: 'starter' } })
  mockPost.mockResolvedValue({ data: { checkout_url: 'https://checkout.stripe.test/session_1' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Professional' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/checkout', { plan: 'professional' })
  expect(redirectTo).toHaveBeenCalledWith('https://checkout.stripe.test/session_1')
})

it('upgrades an active subscription in place and reports the change', async () => {
  mockPost.mockResolvedValue({ data: { status: 'upgraded', new_plan: 'business' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Business' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/upgrade', null, { params: { new_plan: 'business' } })
  expect(await screen.findByText('Your plan is now Business. Stripe prorates the change on your next invoice.')).toBeInTheDocument()
  await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(8))
})

it('schedules a move to Starter at the end of the period', async () => {
  mockPost.mockResolvedValue({ data: { status: 'downgrade_scheduled', new_plan: 'starter', effective_at: '2026-12-31T12:00:00' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Switch to Starter' }))
  })

  expect(await screen.findByText('You will move to Starter at the end of this billing period on Dec 31, 2026.')).toBeInTheDocument()
})

it.each([
  ['resumed', 'Your Business subscription will continue. The cancellation has been removed.'],
  ['unchanged', 'You are already on this plan.'],
  ['downgraded', 'Your plan is now Business.'],
])('reports a %s plan change in plain words', async (status, expected) => {
  mockPost.mockResolvedValue({ data: { status, new_plan: 'business' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Business' }))
  })

  expect(await screen.findByText(expected)).toBeInTheDocument()
})

it('shows the server reason when a plan change is refused', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'Stripe refused the change' } } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Business' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('Stripe refused the change')
})

it('shows a generic message when a plan change fails without a reason', async () => {
  mockPost.mockRejectedValue({})
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Business' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('The plan could not be changed.')
})

it('sends a subscription with an incomplete status through checkout, not the in-place change', async () => {
  serve({ '/v1/billing/subscription': { ...paidSubscription, status: 'incomplete' } })
  mockPost.mockResolvedValue({ data: { checkout_url: 'https://checkout.stripe.test/session_2' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Choose Business' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/checkout', { plan: 'business' })
  expect(redirectTo).toHaveBeenCalledWith('https://checkout.stripe.test/session_2')
})

it('cancels after the owner confirms and says when the subscription ends', async () => {
  jest.spyOn(window, 'confirm').mockReturnValue(true)
  mockPost.mockResolvedValue({ data: { status: 'cancel_scheduled', effective_at: '2026-12-31T12:00:00' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/cancel')
  expect(await screen.findByText('Your subscription ends on Dec 31, 2026.')).toBeInTheDocument()
})

it('reports an immediate cancellation', async () => {
  jest.spyOn(window, 'confirm').mockReturnValue(true)
  mockPost.mockResolvedValue({ data: { status: 'cancelled' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))
  })

  expect(await screen.findByText('Your subscription has been cancelled.')).toBeInTheDocument()
})

it('sends nothing when the owner declines the cancellation prompt', async () => {
  jest.spyOn(window, 'confirm').mockReturnValue(false)
  await renderPage()

  fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))

  expect(mockPost).not.toHaveBeenCalled()
})

it('shows a generic message when the cancellation fails', async () => {
  jest.spyOn(window, 'confirm').mockReturnValue(true)
  mockPost.mockRejectedValue({})
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Cancel subscription' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('The subscription could not be cancelled.')
})

it('opens the Stripe billing portal for the payment method and invoices', async () => {
  mockPost.mockResolvedValue({ data: { portal_url: 'https://billing.stripe.test/portal_1' } })
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Manage payment method and invoices' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/billing/portal')
  expect(redirectTo).toHaveBeenCalledWith('https://billing.stripe.test/portal_1')
})

it('shows a generic message when the billing portal cannot be opened', async () => {
  mockPost.mockRejectedValue({})
  await renderPage()

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Manage payment method and invoices' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('The billing portal could not be opened.')
})

it('lists invoices with their status and a link to the hosted page', async () => {
  await renderPage()

  expect(screen.getByText('INV-0001 · Nov 1, 2026 · paid')).toBeInTheDocument()
  expect(screen.getByRole('link', { name: 'View' })).toHaveAttribute('href', 'https://invoice.stripe.test/in_1')
})

it('labels an invoice without a number and without a hosted link', async () => {
  serve({ '/v1/billing/invoices': [{ ...invoice, number: null, hosted_invoice_url: null }] })
  await renderPage()

  expect(screen.getByText('Invoice · Nov 1, 2026 · paid')).toBeInTheDocument()
  expect(screen.queryByRole('link', { name: 'View' })).not.toBeInTheDocument()
})

it('says there are no invoices yet, including when the invoice list cannot be read', async () => {
  serve({ '/v1/billing/invoices': failing({}) })
  await renderPage()

  expect(screen.getByText('No invoices yet.')).toBeInTheDocument()
})
