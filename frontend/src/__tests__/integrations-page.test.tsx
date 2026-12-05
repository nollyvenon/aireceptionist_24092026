import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import IntegrationsPage from '@/app/dashboard/settings/integrations/page'
import {
  createOutboundWebhook,
  fetchDeliveries,
  fetchIntegrations,
  fetchOutboundWebhooks,
  fetchRole,
  fetchSubscribableEvents,
  IntegrationStatus,
  OutboundWebhook,
  saveWebhookUrl,
  startOAuth,
  syncIntegration,
  testIntegration,
} from '@/lib/integrations'

jest.mock('@/lib/integrations', () => {
  const actual = jest.requireActual('@/lib/integrations')
  return {
    ...actual,
    fetchRole: jest.fn(),
    fetchIntegrations: jest.fn(),
    fetchSubscribableEvents: jest.fn(),
    startOAuth: jest.fn(),
    saveWebhookUrl: jest.fn(),
    saveNotificationEvents: jest.fn(),
    testIntegration: jest.fn(),
    syncIntegration: jest.fn(),
    disconnectIntegration: jest.fn(),
    fetchOutboundWebhooks: jest.fn(),
    createOutboundWebhook: jest.fn(),
    updateOutboundWebhook: jest.fn(),
    rotateOutboundWebhookSecret: jest.fn(),
    deleteOutboundWebhook: jest.fn(),
    testOutboundWebhook: jest.fn(),
    fetchDeliveries: jest.fn(),
  }
})

const mocked = {
  fetchRole: fetchRole as jest.MockedFunction<typeof fetchRole>,
  fetchIntegrations: fetchIntegrations as jest.MockedFunction<typeof fetchIntegrations>,
  fetchSubscribableEvents: fetchSubscribableEvents as jest.MockedFunction<typeof fetchSubscribableEvents>,
  startOAuth: startOAuth as jest.MockedFunction<typeof startOAuth>,
  saveWebhookUrl: saveWebhookUrl as jest.MockedFunction<typeof saveWebhookUrl>,
  testIntegration: testIntegration as jest.MockedFunction<typeof testIntegration>,
  syncIntegration: syncIntegration as jest.MockedFunction<typeof syncIntegration>,
  fetchOutboundWebhooks: fetchOutboundWebhooks as jest.MockedFunction<typeof fetchOutboundWebhooks>,
  createOutboundWebhook: createOutboundWebhook as jest.MockedFunction<typeof createOutboundWebhook>,
  fetchDeliveries: fetchDeliveries as jest.MockedFunction<typeof fetchDeliveries>,
}

const EVENTS = ['appointment.requested', 'appointment.created', 'appointment.updated', 'contact.created']

function integration(overrides: Partial<IntegrationStatus> & Pick<IntegrationStatus, 'provider' | 'label' | 'kind' | 'auth'>): IntegrationStatus {
  return {
    description: `${overrides.label} description`,
    available: true,
    status: 'not_connected',
    external_account: null,
    connected_at: null,
    last_synced_at: null,
    last_error: null,
    events: [],
    linked_records: null,
    ...overrides,
  }
}

const CATALOG: IntegrationStatus[] = [
  integration({ provider: 'google_calendar', label: 'Google Calendar', kind: 'calendar', auth: 'oauth' }),
  integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url' }),
  integration({
    provider: 'hubspot',
    label: 'HubSpot',
    kind: 'crm',
    auth: 'oauth',
    status: 'connected',
    external_account: 'HubSpot portal 4417',
    linked_records: 2,
    last_synced_at: '2026-12-01T10:00:00',
  }),
]

const ENDPOINT: OutboundWebhook = {
  id: 'ep-1',
  name: 'Zapier',
  url_host: 'hooks.zapier.com',
  events: ['contact.created'],
  is_active: true,
  created_at: '2026-12-01T10:00:00',
  updated_at: null,
}

let assign: jest.Mock

function setLocation(search: string) {
  assign = jest.fn()
  delete (window as { location?: unknown }).location
  Object.defineProperty(window, 'location', {
    configurable: true,
    value: { search, assign },
  })
}

function setUp(role: string, catalog: IntegrationStatus[] = CATALOG) {
  mocked.fetchRole.mockResolvedValue(role)
  mocked.fetchIntegrations.mockResolvedValue(catalog)
  mocked.fetchSubscribableEvents.mockResolvedValue(EVENTS)
  mocked.fetchOutboundWebhooks.mockResolvedValue([ENDPOINT])
  mocked.fetchDeliveries.mockResolvedValue([])
}

beforeEach(() => {
  jest.clearAllMocks()
  setLocation('')
})

describe('IntegrationsPage', () => {
  it('lets an owner connect an available OAuth provider', async () => {
    setUp('tenant_owner')
    mocked.startOAuth.mockResolvedValue('https://accounts.google.com/o/oauth2/v2/auth?state=abc')

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect Google Calendar' }))

    await waitFor(() => expect(assign).toHaveBeenCalledWith('https://accounts.google.com/o/oauth2/v2/auth?state=abc'))
    expect(mocked.startOAuth).toHaveBeenCalledWith('google_calendar')
  })

  it('explains a provider that has no OAuth app on this server instead of offering to connect', async () => {
    setUp('tenant_owner', [
      integration({ provider: 'google_calendar', label: 'Google Calendar', kind: 'calendar', auth: 'oauth', available: false }),
    ])

    render(<IntegrationsPage />)

    expect(await screen.findByText(/has no Google Calendar app yet/)).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Connect Google Calendar' })).not.toBeInTheDocument()
  })

  it('shows read-only controls to a member who cannot change integrations', async () => {
    setUp('receptionist')

    render(<IntegrationsPage />)

    expect(await screen.findByText('Only owners and managers can change integrations.')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Connect Google Calendar' })).toBeDisabled()
    expect(screen.getByRole('button', { name: 'Create endpoint' })).toBeDisabled()
  })

  it('reports the outcome of a callback that came back with an error', async () => {
    setUp('tenant_owner')
    setLocation('?provider=hubspot&result=error&reason=denied')

    render(<IntegrationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('The provider authorization was declined.')
  })

  it('reports a successful callback for the connected provider', async () => {
    setUp('tenant_owner')
    setLocation('?provider=slack&result=connected')

    render(<IntegrationsPage />)

    expect(await screen.findByRole('status')).toHaveTextContent('Slack is connected.')
  })

  it('connects Slack with its webhook URL and reloads the status', async () => {
    setUp('manager')
    mocked.saveWebhookUrl.mockResolvedValue(
      integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url', status: 'connected' }),
    )

    render(<IntegrationsPage />)
    const form = await screen.findByRole('form', { name: 'Slack webhook URL' })
    fireEvent.change(within(form).getByRole('textbox'), {
      target: { value: 'https://hooks.slack.com/services/T000/B000/token' },
    })
    fireEvent.click(within(form).getByRole('button', { name: 'Connect' }))

    await waitFor(() =>
      expect(mocked.saveWebhookUrl).toHaveBeenCalledWith('slack', 'https://hooks.slack.com/services/T000/B000/token'),
    )
    expect(mocked.fetchIntegrations).toHaveBeenCalledTimes(2)
  })

  it('shows how many contacts a CRM has linked and runs a sync on request', async () => {
    setUp('tenant_owner')
    mocked.syncIntegration.mockResolvedValue({ status: 'queued', message: 'Contact sync with HubSpot is queued.' })

    render(<IntegrationsPage />)
    expect(await screen.findByText(/2 linked contacts, last synced/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Sync contacts now' }))

    await waitFor(() => expect(mocked.syncIntegration).toHaveBeenCalledWith('hubspot'))
    expect(await screen.findByRole('status')).toHaveTextContent('Contact sync with HubSpot is queued.')
  })

  it('runs a connection test and shows the provider message', async () => {
    setUp('tenant_owner')
    mocked.testIntegration.mockResolvedValue({ status: 'connected', message: 'Connected as HubSpot portal 4417.' })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Test connection' }))

    await waitFor(() => expect(mocked.testIntegration).toHaveBeenCalledWith('hubspot'))
  })

  it('creates an outbound endpoint and reveals its signing secret once', async () => {
    setUp('tenant_owner')
    mocked.createOutboundWebhook.mockResolvedValue({
      ...ENDPOINT,
      id: 'ep-2',
      name: 'Partner',
      url_host: 'hooks.partner.example.test',
      signing_secret: 'whsec_shown_once',
    })
    mocked.fetchOutboundWebhooks.mockResolvedValue([ENDPOINT])

    render(<IntegrationsPage />)
    const form = await screen.findByRole('form', { name: 'New outbound webhook' })
    fireEvent.change(within(form).getByLabelText('Name'), { target: { value: 'Partner' } })
    fireEvent.change(within(form).getByLabelText('HTTPS URL'), { target: { value: 'https://hooks.partner.example.test/in' } })
    fireEvent.click(within(form).getByRole('checkbox', { name: 'Contact created' }))
    fireEvent.click(within(form).getByRole('button', { name: 'Create endpoint' }))

    expect(await screen.findByText('whsec_shown_once')).toBeInTheDocument()
    expect(mocked.createOutboundWebhook).toHaveBeenCalledWith({
      name: 'Partner',
      url: 'https://hooks.partner.example.test/in',
      events: ['contact.created'],
    })
    fireEvent.click(screen.getByRole('button', { name: 'I have copied it' }))
    expect(screen.queryByText('whsec_shown_once')).not.toBeInTheDocument()
  })

  it('opens an endpoint delivery history when asked', async () => {
    setUp('tenant_owner')
    mocked.fetchDeliveries.mockResolvedValue([
      {
        id: 'd-1',
        event_id: 'e-1',
        event_type: 'contact.created',
        status: 'delivered',
        attempts: 1,
        response_status: 200,
        last_error: null,
        created_at: '2026-12-01T10:00:00',
        delivered_at: '2026-12-01T10:00:01',
      },
    ])

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Deliveries' }))

    expect(await screen.findByRole('table', { name: 'Deliveries for Zapier' })).toBeInTheDocument()
    expect(screen.getByRole('cell', { name: 'delivered' })).toBeInTheDocument()
    expect(mocked.fetchDeliveries).toHaveBeenCalledWith('ep-1')
  })

  it('shows a clear error when the page cannot load', async () => {
    mocked.fetchRole.mockRejectedValue(new Error('network down'))
    mocked.fetchIntegrations.mockResolvedValue([])
    mocked.fetchSubscribableEvents.mockResolvedValue([])

    render(<IntegrationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load integrations.')
  })
})
