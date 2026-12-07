import api from '@/lib/api'
import {
  createOutboundWebhook,
  deleteOutboundWebhook,
  describeCallbackReason,
  disconnectIntegration,
  fetchDeliveries,
  fetchIntegrations,
  fetchOutboundWebhooks,
  fetchSubscribableEvents,
  rotateOutboundWebhookSecret,
  saveNotificationEvents,
  saveWebhookUrl,
  startOAuth,
  syncIntegration,
  testIntegration,
  testOutboundWebhook,
  updateOutboundWebhook,
} from '@/lib/integrations'

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: {
    get: jest.fn(),
    post: jest.fn(),
    put: jest.fn(),
    patch: jest.fn(),
    delete: jest.fn(),
  },
}))

const client = api as unknown as {
  get: jest.Mock
  post: jest.Mock
  put: jest.Mock
  patch: jest.Mock
  delete: jest.Mock
}

beforeEach(() => {
  jest.resetAllMocks()
})

describe('integration status calls', () => {
  it('lists integrations from the items envelope', async () => {
    const items = [{ provider: 'slack' }]
    client.get.mockResolvedValue({ data: { items } })

    await expect(fetchIntegrations()).resolves.toEqual(items)
    expect(client.get).toHaveBeenCalledWith('/v1/integrations')
  })

  it('lists the events an endpoint may subscribe to', async () => {
    client.get.mockResolvedValue({ data: { items: ['contact.created'] } })

    await expect(fetchSubscribableEvents()).resolves.toEqual(['contact.created'])
    expect(client.get).toHaveBeenCalledWith('/v1/integrations/events')
  })

  it('returns the consent URL that starts an OAuth connection', async () => {
    client.post.mockResolvedValue({ data: { authorization_url: 'https://login.example.test/consent' } })

    await expect(startOAuth('hubspot')).resolves.toBe('https://login.example.test/consent')
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/hubspot/oauth/start')
  })

  it('saves an incoming webhook URL', async () => {
    const status = { provider: 'slack', status: 'connected' }
    client.put.mockResolvedValue({ data: status })

    await expect(saveWebhookUrl('slack', 'https://hooks.slack.com/services/T/B/x')).resolves.toEqual(status)
    expect(client.put).toHaveBeenCalledWith('/v1/integrations/slack/webhook-url', {
      webhook_url: 'https://hooks.slack.com/services/T/B/x',
    })
  })

  it('saves the events an integration sends', async () => {
    client.patch.mockResolvedValue({ data: { provider: 'teams' } })

    await expect(saveNotificationEvents('teams', ['appointment.created'])).resolves.toEqual({ provider: 'teams' })
    expect(client.patch).toHaveBeenCalledWith('/v1/integrations/teams/settings', { events: ['appointment.created'] })
  })

  it('runs a connection test', async () => {
    client.post.mockResolvedValue({ data: { status: 'connected', message: 'ok' } })

    await expect(testIntegration('slack')).resolves.toEqual({ status: 'connected', message: 'ok' })
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/slack/test')
  })

  it('queues a contact sync', async () => {
    client.post.mockResolvedValue({ data: { status: 'queued', message: 'queued' } })

    await expect(syncIntegration('hubspot')).resolves.toEqual({ status: 'queued', message: 'queued' })
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/hubspot/sync')
  })

  it('disconnects an integration and reports whether access was revoked', async () => {
    client.delete.mockResolvedValue({ data: { status: 'disconnected', revoked_at_provider: false } })

    await expect(disconnectIntegration('hubspot')).resolves.toEqual({
      status: 'disconnected',
      revoked_at_provider: false,
    })
    expect(client.delete).toHaveBeenCalledWith('/v1/integrations/hubspot')
  })
})

describe('outbound webhook calls', () => {
  const endpoint = { id: 'ep-1', name: 'Zapier', is_active: true }

  it('lists endpoints from the items envelope', async () => {
    client.get.mockResolvedValue({ data: { items: [endpoint] } })

    await expect(fetchOutboundWebhooks()).resolves.toEqual([endpoint])
    expect(client.get).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks')
  })

  it('creates an endpoint and returns its one-time signing secret', async () => {
    const input = { name: 'Zapier', url: 'https://hooks.zapier.com/x', events: ['contact.created'] }
    client.post.mockResolvedValue({ data: { ...endpoint, signing_secret: 'whsec_once' } })

    await expect(createOutboundWebhook(input)).resolves.toMatchObject({ signing_secret: 'whsec_once' })
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks', input)
  })

  it('changes an endpoint', async () => {
    client.patch.mockResolvedValue({ data: { ...endpoint, is_active: false } })

    await expect(updateOutboundWebhook('ep-1', { is_active: false })).resolves.toMatchObject({ is_active: false })
    expect(client.patch).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks/ep-1', { is_active: false })
  })

  it('rotates an endpoint signing secret', async () => {
    client.post.mockResolvedValue({ data: { id: 'ep-1', signing_secret: 'whsec_new' } })

    await expect(rotateOutboundWebhookSecret('ep-1')).resolves.toEqual({ id: 'ep-1', signing_secret: 'whsec_new' })
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks/ep-1/rotate-secret')
  })

  it('deletes an endpoint', async () => {
    client.delete.mockResolvedValue({ data: null })

    await expect(deleteOutboundWebhook('ep-1')).resolves.toBeUndefined()
    expect(client.delete).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks/ep-1')
  })

  it('sends a test event to an endpoint', async () => {
    client.post.mockResolvedValue({ data: { status: 'queued', message: 'Test event queued.' } })

    await expect(testOutboundWebhook('ep-1')).resolves.toEqual({ status: 'queued', message: 'Test event queued.' })
    expect(client.post).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks/ep-1/test')
  })

  it('lists the deliveries of an endpoint', async () => {
    const delivery = { id: 'd-1', status: 'delivered' }
    client.get.mockResolvedValue({ data: { items: [delivery] } })

    await expect(fetchDeliveries('ep-1')).resolves.toEqual([delivery])
    expect(client.get).toHaveBeenCalledWith('/v1/integrations/outbound-webhooks/ep-1/deliveries')
  })
})

describe('describeCallbackReason', () => {
  it('describes a callback with no reason in general terms', () => {
    expect(describeCallbackReason(null)).toBe('The integration could not be connected.')
  })

  it.each([
    ['denied', 'The provider authorization was declined.'],
    ['missing_code', 'The provider did not return an authorization code. Try connecting again.'],
    ['exchange_failed', 'The provider would not complete the connection. Try again.'],
    ['not_allowed', 'Only owners and managers can connect integrations.'],
    ['invalid_state', 'The connection request expired or was not recognised. Start it again from this page.'],
    ['other_calendar_connected', 'Another calendar is already the booking calendar. Disconnect it first.'],
  ])('maps the %s reason to its message', (reason, message) => {
    expect(describeCallbackReason(reason)).toBe(message)
  })

  it('does not echo an unknown reason from the URL', () => {
    expect(describeCallbackReason('<script>x</script>')).toBe('The integration could not be connected.')
  })
})
