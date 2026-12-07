import api from '@/lib/api'

export { CONFIG_ROLES, describeError, fetchRole } from '@/lib/providers'

export type IntegrationKind = 'calendar' | 'notification' | 'crm'
export type IntegrationAuth = 'oauth' | 'webhook_url'
export type IntegrationState = 'not_connected' | 'connected' | 'needs_reauth'

export interface IntegrationStatus {
  provider: string
  label: string
  description: string
  kind: IntegrationKind
  auth: IntegrationAuth
  available: boolean
  status: IntegrationState
  external_account: string | null
  connected_at: string | null
  last_synced_at: string | null
  last_error: string | null
  events: string[]
  linked_records: number | null
}

export interface ProviderAction {
  status: string
  message: string
  delivery_id?: string | null
}

export interface DisconnectResult {
  status: string
  revoked_at_provider: boolean
}

export interface OutboundWebhook {
  id: string
  name: string
  url_host: string
  events: string[]
  is_active: boolean
  created_at: string
  updated_at: string | null
}

export interface CreatedOutboundWebhook extends OutboundWebhook {
  signing_secret: string
}

export interface OutboundWebhookInput {
  name: string
  url: string
  events: string[]
}

export interface Delivery {
  id: string
  event_id: string
  event_type: string
  status: 'pending' | 'retrying' | 'delivered' | 'dead'
  attempts: number
  response_status: number | null
  last_error: string | null
  created_at: string
  delivered_at: string | null
}

export async function fetchIntegrations(): Promise<IntegrationStatus[]> {
  const { data } = await api.get<{ items: IntegrationStatus[] }>('/v1/integrations')
  return data.items
}

export async function fetchSubscribableEvents(): Promise<string[]> {
  const { data } = await api.get<{ items: string[] }>('/v1/integrations/events')
  return data.items
}

/** Start a provider's consent flow. The caller sends the browser to the returned URL. */
export async function startOAuth(provider: string): Promise<string> {
  const { data } = await api.post<{ authorization_url: string }>(`/v1/integrations/${provider}/oauth/start`)
  return data.authorization_url
}

export async function saveWebhookUrl(provider: string, webhookUrl: string): Promise<IntegrationStatus> {
  const { data } = await api.put<IntegrationStatus>(`/v1/integrations/${provider}/webhook-url`, {
    webhook_url: webhookUrl,
  })
  return data
}

export async function saveNotificationEvents(provider: string, events: string[]): Promise<IntegrationStatus> {
  const { data } = await api.patch<IntegrationStatus>(`/v1/integrations/${provider}/settings`, { events })
  return data
}

export async function testIntegration(provider: string): Promise<ProviderAction> {
  const { data } = await api.post<ProviderAction>(`/v1/integrations/${provider}/test`)
  return data
}

export async function syncIntegration(provider: string): Promise<ProviderAction> {
  const { data } = await api.post<ProviderAction>(`/v1/integrations/${provider}/sync`)
  return data
}

export async function disconnectIntegration(provider: string): Promise<DisconnectResult> {
  const { data } = await api.delete<DisconnectResult>(`/v1/integrations/${provider}`)
  return data
}

export async function fetchOutboundWebhooks(): Promise<OutboundWebhook[]> {
  const { data } = await api.get<{ items: OutboundWebhook[] }>('/v1/integrations/outbound-webhooks')
  return data.items
}

export async function createOutboundWebhook(input: OutboundWebhookInput): Promise<CreatedOutboundWebhook> {
  const { data } = await api.post<CreatedOutboundWebhook>('/v1/integrations/outbound-webhooks', input)
  return data
}

export async function updateOutboundWebhook(
  id: string,
  changes: Partial<{ name: string; url: string; events: string[]; is_active: boolean }>,
): Promise<OutboundWebhook> {
  const { data } = await api.patch<OutboundWebhook>(`/v1/integrations/outbound-webhooks/${id}`, changes)
  return data
}

export async function rotateOutboundWebhookSecret(id: string): Promise<{ id: string; signing_secret: string }> {
  const { data } = await api.post<{ id: string; signing_secret: string }>(
    `/v1/integrations/outbound-webhooks/${id}/rotate-secret`,
  )
  return data
}

export async function deleteOutboundWebhook(id: string): Promise<void> {
  await api.delete(`/v1/integrations/outbound-webhooks/${id}`)
}

export async function testOutboundWebhook(id: string): Promise<ProviderAction> {
  const { data } = await api.post<ProviderAction>(`/v1/integrations/outbound-webhooks/${id}/test`)
  return data
}

export async function fetchDeliveries(id: string): Promise<Delivery[]> {
  const { data } = await api.get<{ items: Delivery[] }>(`/v1/integrations/outbound-webhooks/${id}/deliveries`)
  return data.items
}

/** Messages for the result the callback put in the URL. The API sends only these fixed codes. */
const CALLBACK_MESSAGES: Record<string, string> = {
  denied: 'The provider authorization was declined.',
  missing_code: 'The provider did not return an authorization code. Try connecting again.',
  exchange_failed: 'The provider would not complete the connection. Try again.',
  not_allowed: 'Only owners and managers can connect integrations.',
  invalid_state: 'The connection request expired or was not recognised. Start it again from this page.',
  other_calendar_connected: 'Another calendar is already the booking calendar. Disconnect it first.',
}

export function describeCallbackReason(reason: string | null): string {
  if (!reason) return 'The integration could not be connected.'
  return CALLBACK_MESSAGES[reason] ?? 'The integration could not be connected.'
}
