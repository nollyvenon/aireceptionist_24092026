import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import IntegrationsPage from '@/app/dashboard/settings/integrations/page'
import {
  createOutboundWebhook,
  deleteOutboundWebhook,
  disconnectIntegration,
  fetchDeliveries,
  fetchIntegrations,
  fetchOutboundWebhooks,
  fetchRole,
  fetchSubscribableEvents,
  IntegrationStatus,
  OutboundWebhook,
  rotateOutboundWebhookSecret,
  saveNotificationEvents,
  saveWebhookUrl,
  startOAuth,
  syncIntegration,
  testIntegration,
  testOutboundWebhook,
  updateOutboundWebhook,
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

const EVENTS = ['appointment.requested', 'appointment.created', 'appointment.updated', 'contact.created']

function integration(
  overrides: Partial<IntegrationStatus> & Pick<IntegrationStatus, 'provider' | 'label' | 'kind' | 'auth'>,
): IntegrationStatus {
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

const ENDPOINT: OutboundWebhook = {
  id: 'ep-1',
  name: 'Zapier',
  url_host: 'hooks.zapier.com',
  events: ['contact.created'],
  is_active: true,
  created_at: '2026-12-01T10:00:00',
  updated_at: null,
}

function setUp(catalog: IntegrationStatus[], endpoints: OutboundWebhook[] = [ENDPOINT], role = 'tenant_owner') {
  jest.mocked(fetchRole).mockResolvedValue(role)
  jest.mocked(fetchIntegrations).mockResolvedValue(catalog)
  jest.mocked(fetchSubscribableEvents).mockResolvedValue(EVENTS)
  jest.mocked(fetchOutboundWebhooks).mockResolvedValue(endpoints)
  jest.mocked(fetchDeliveries).mockResolvedValue([])
}

function setLocation(search: string) {
  const assign = jest.fn()
  delete (window as { location?: unknown }).location
  Object.defineProperty(window, 'location', { configurable: true, value: { search, assign } })
  return assign
}

beforeEach(() => {
  jest.resetAllMocks()
  setLocation('')
})

describe('connection states and OAuth', () => {
  it('asks for reauthorisation and shows the last error of an integration that lost access', async () => {
    setUp([
      integration({
        provider: 'google_calendar',
        label: 'Google Calendar',
        kind: 'calendar',
        auth: 'oauth',
        status: 'needs_reauth',
        last_error: 'invalid_grant',
      }),
    ])

    render(<IntegrationsPage />)

    const card = await screen.findByRole('region', { name: 'Google Calendar' })
    expect(within(card).getByText('Needs reconnecting')).toBeInTheDocument()
    expect(within(card).getByText(/refused the saved authorization/)).toBeInTheDocument()
    expect(within(card).getByText('Last error: invalid_grant')).toBeInTheDocument()
    expect(within(card).getByRole('button', { name: 'Reconnect Google Calendar' })).toBeEnabled()
  })

  it('reports a consent flow that fails to start', async () => {
    setUp([integration({ provider: 'google_calendar', label: 'Google Calendar', kind: 'calendar', auth: 'oauth' })])
    jest.mocked(startOAuth).mockRejectedValue(new Error('network down'))

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Connect Google Calendar' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Google Calendar could not be connected.')
  })

  it('shows a general message for a callback that failed without a reason', async () => {
    setLocation('?provider=slack&result=error')
    setUp([integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url' })])

    render(<IntegrationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('The integration could not be connected.')
  })

  it('reports a connected callback for a provider the page does not list', async () => {
    setLocation('?provider=unknown&result=connected')
    setUp([integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url' })])

    render(<IntegrationsPage />)

    expect(await screen.findByRole('status')).toHaveTextContent('The integration is connected.')
  })

  it('shows zero linked contacts for a connected CRM that has never synced', async () => {
    setUp([
      integration({
        provider: 'hubspot',
        label: 'HubSpot',
        kind: 'crm',
        auth: 'oauth',
        status: 'connected',
        external_account: 'HubSpot portal 4417',
      }),
    ])

    render(<IntegrationsPage />)

    expect(await screen.findByText('0 linked contacts, not synced yet')).toBeInTheDocument()
    expect(screen.getByText('Account: HubSpot portal 4417')).toBeInTheDocument()
  })
})

describe('connected integrations', () => {
  it('disconnects a CRM and reports that its access was revoked', async () => {
    setUp([
      integration({
        provider: 'hubspot',
        label: 'HubSpot',
        kind: 'crm',
        auth: 'oauth',
        status: 'connected',
        linked_records: 2,
      }),
    ])
    jest.mocked(disconnectIntegration).mockResolvedValue({ status: 'disconnected', revoked_at_provider: true })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))

    expect(await screen.findByRole('status')).toHaveTextContent('HubSpot is disconnected and its access was revoked.')
    expect(disconnectIntegration).toHaveBeenCalledWith('hubspot')
  })

  it('reports a plain disconnect when the provider could not revoke access', async () => {
    setUp([
      integration({ provider: 'hubspot', label: 'HubSpot', kind: 'crm', auth: 'oauth', status: 'connected', linked_records: 0 }),
    ])
    jest.mocked(disconnectIntegration).mockResolvedValue({ status: 'disconnected', revoked_at_provider: false })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Disconnect' }))

    expect(await screen.findByRole('status')).toHaveTextContent('HubSpot is disconnected.')
  })

  it('reports a failed connection test', async () => {
    setUp([
      integration({ provider: 'hubspot', label: 'HubSpot', kind: 'crm', auth: 'oauth', status: 'connected', linked_records: 0 }),
    ])
    jest.mocked(testIntegration).mockRejectedValue(new Error('timeout'))

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Test connection' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('HubSpot: the request failed.')
  })

  it('reports a failed contact sync', async () => {
    setUp([
      integration({ provider: 'hubspot', label: 'HubSpot', kind: 'crm', auth: 'oauth', status: 'connected', linked_records: 0 }),
    ])
    jest.mocked(syncIntegration).mockRejectedValue(new Error('timeout'))

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Sync contacts now' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('HubSpot: the request failed.')
  })

  it('saves the events a connected Slack channel receives', async () => {
    setUp([
      integration({
        provider: 'slack',
        label: 'Slack',
        kind: 'notification',
        auth: 'webhook_url',
        status: 'connected',
        events: ['contact.created'],
      }),
    ])
    jest.mocked(saveNotificationEvents).mockResolvedValue(
      integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url', status: 'connected' }),
    )

    render(<IntegrationsPage />)
    const card = await screen.findByRole('region', { name: 'Slack' })
    fireEvent.click(within(card).getByRole('checkbox', { name: 'Contact created' }))
    fireEvent.click(within(card).getByRole('checkbox', { name: 'Appointment booked' }))
    fireEvent.click(within(card).getByRole('button', { name: 'Save events' }))

    await waitFor(() => expect(saveNotificationEvents).toHaveBeenCalledWith('slack', ['appointment.created']))
    expect(await screen.findByRole('status')).toHaveTextContent('Events saved.')
  })

  it('replaces the webhook URL of a connected Slack channel', async () => {
    setUp([
      integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url', status: 'connected' }),
    ])
    jest.mocked(saveWebhookUrl).mockResolvedValue(
      integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url', status: 'connected' }),
    )

    render(<IntegrationsPage />)
    const form = await screen.findByRole('form', { name: 'Slack webhook URL' })
    fireEvent.change(within(form).getByRole('textbox'), {
      target: { value: '  https://hooks.slack.com/services/T000/B000/new  ' },
    })
    fireEvent.click(within(form).getByRole('button', { name: 'Replace webhook URL' }))

    await waitFor(() =>
      expect(saveWebhookUrl).toHaveBeenCalledWith('slack', 'https://hooks.slack.com/services/T000/B000/new'),
    )
    expect(await screen.findByRole('status')).toHaveTextContent('Slack is connected.')
  })

  it('reports a failed webhook URL save', async () => {
    setUp([integration({ provider: 'slack', label: 'Slack', kind: 'notification', auth: 'webhook_url' })])
    jest.mocked(saveWebhookUrl).mockRejectedValue(new Error('bad'))

    render(<IntegrationsPage />)
    const form = await screen.findByRole('form', { name: 'Slack webhook URL' })
    fireEvent.change(within(form).getByRole('textbox'), { target: { value: 'https://hooks.slack.com/services/x' } })
    fireEvent.click(within(form).getByRole('button', { name: 'Connect' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Slack: the request failed.')
  })
})

describe('outbound webhook endpoints', () => {
  it('pauses an active endpoint', async () => {
    setUp([])
    jest.mocked(updateOutboundWebhook).mockResolvedValue({ ...ENDPOINT, is_active: false })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Pause' }))

    await waitFor(() => expect(updateOutboundWebhook).toHaveBeenCalledWith('ep-1', { is_active: false }))
    expect(await screen.findByRole('status')).toHaveTextContent('Endpoint paused.')
  })

  it('resumes a paused endpoint and shows it as paused until then', async () => {
    setUp([], [{ ...ENDPOINT, is_active: false }])
    jest.mocked(updateOutboundWebhook).mockResolvedValue({ ...ENDPOINT, is_active: true })

    render(<IntegrationsPage />)
    expect(await screen.findByText(/Paused/)).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Resume' }))

    await waitFor(() => expect(updateOutboundWebhook).toHaveBeenCalledWith('ep-1', { is_active: true }))
    expect(await screen.findByRole('status')).toHaveTextContent('Endpoint resumed.')
  })

  it('rotates the signing secret and shows the new one once', async () => {
    setUp([])
    jest.mocked(rotateOutboundWebhookSecret).mockResolvedValue({ id: 'ep-1', signing_secret: 'whsec_rotated' })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Rotate secret' }))

    expect(await screen.findByText('whsec_rotated')).toBeInTheDocument()
    expect(rotateOutboundWebhookSecret).toHaveBeenCalledWith('ep-1')
  })

  it('deletes an endpoint and keeps its delivery history for audit', async () => {
    setUp([])
    jest.mocked(deleteOutboundWebhook).mockResolvedValue(undefined)

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Delete' }))

    expect(await screen.findByRole('status')).toHaveTextContent(
      'Endpoint deleted. Its delivery history is kept for audit.',
    )
    expect(deleteOutboundWebhook).toHaveBeenCalledWith('ep-1')
  })

  it('sends a test event to an endpoint', async () => {
    setUp([])
    jest.mocked(testOutboundWebhook).mockResolvedValue({ status: 'queued', message: 'Test event queued.' })

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Send test' }))

    expect(await screen.findByRole('status')).toHaveTextContent('Test event queued.')
  })

  it('reports a failed endpoint creation', async () => {
    setUp([])
    jest.mocked(createOutboundWebhook).mockRejectedValue(new Error('boom'))

    render(<IntegrationsPage />)
    const form = await screen.findByRole('form', { name: 'New outbound webhook' })
    fireEvent.change(within(form).getByLabelText('Name'), { target: { value: 'Partner' } })
    fireEvent.change(within(form).getByLabelText('HTTPS URL'), { target: { value: 'https://hooks.partner.example.test/in' } })
    fireEvent.click(within(form).getByRole('checkbox', { name: 'Contact created' }))
    fireEvent.click(within(form).getByRole('button', { name: 'Create endpoint' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The webhook request failed.')
  })

  it('opens and closes the delivery history, showing a delivery with no HTTP response', async () => {
    setUp([])
    jest.mocked(fetchDeliveries).mockResolvedValue([
      {
        id: 'd-1',
        event_id: 'e-1',
        event_type: 'custom.event',
        status: 'pending',
        attempts: 0,
        response_status: null,
        last_error: null,
        created_at: '2026-12-01T10:00:00',
        delivered_at: null,
      },
    ])

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Deliveries' }))

    const table = await screen.findByRole('table', { name: 'Deliveries for Zapier' })
    expect(within(table).getByRole('cell', { name: '–' })).toBeInTheDocument()
    expect(within(table).getByRole('cell', { name: 'custom.event' })).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Hide deliveries' }))
    expect(screen.queryByRole('table', { name: 'Deliveries for Zapier' })).not.toBeInTheDocument()
  })

  it('says when an endpoint has no deliveries yet', async () => {
    setUp([])

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Deliveries' }))

    expect(await screen.findByText('No deliveries yet.')).toBeInTheDocument()
  })

  it('reports when deliveries cannot be loaded', async () => {
    setUp([])
    jest.mocked(fetchDeliveries).mockRejectedValue(new Error('down'))

    render(<IntegrationsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Deliveries' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load deliveries.')
  })

  it('says when there are no endpoints yet', async () => {
    setUp([], [])

    render(<IntegrationsPage />)

    expect(await screen.findByText('No endpoints yet.')).toBeInTheDocument()
  })

  it('reports when endpoints cannot be loaded', async () => {
    setUp([])
    jest.mocked(fetchOutboundWebhooks).mockRejectedValue(new Error('down'))

    render(<IntegrationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load webhook endpoints.')
  })

  it('shows an event name the page does not recognise as its raw code', async () => {
    setUp([], [{ ...ENDPOINT, events: ['custom.event'] }])

    render(<IntegrationsPage />)

    expect(await screen.findByText(/custom\.event/)).toBeInTheDocument()
  })
})
