'use client'

import { FormEvent, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  CONFIG_ROLES,
  CreatedOutboundWebhook,
  Delivery,
  IntegrationStatus,
  OutboundWebhook,
  createOutboundWebhook,
  deleteOutboundWebhook,
  describeCallbackReason,
  describeError,
  disconnectIntegration,
  fetchDeliveries,
  fetchIntegrations,
  fetchOutboundWebhooks,
  fetchRole,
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

type Feedback = { tone: 'success' | 'error'; text: string } | null

const EVENT_LABELS: Record<string, string> = {
  'appointment.requested': 'Appointment requested',
  'appointment.created': 'Appointment booked',
  'appointment.updated': 'Appointment changed',
  'contact.created': 'Contact created',
}

const STATE_LABELS: Record<IntegrationStatus['status'], string> = {
  not_connected: 'Not connected',
  connected: 'Connected',
  needs_reauth: 'Needs reconnecting',
}

const STATE_STYLES: Record<IntegrationStatus['status'], string> = {
  not_connected: 'bg-gray-100 text-gray-700',
  connected: 'bg-green-100 text-green-800',
  needs_reauth: 'bg-red-100 text-red-800',
}

function eventLabel(event: string): string {
  return EVENT_LABELS[event] ?? event
}

function formatTimestamp(value: string): string {
  return new Date(value).toLocaleString()
}

function readCallbackResult(): { provider: string; result: string; reason: string | null } | null {
  const params = new URLSearchParams(window.location.search)
  const result = params.get('result')
  if (!result) return null
  return { provider: params.get('provider') ?? '', result, reason: params.get('reason') }
}

function EventChoices({
  subscribable,
  selected,
  disabled,
  onChange,
}: {
  subscribable: string[]
  selected: string[]
  disabled: boolean
  onChange: (events: string[]) => void
}) {
  return (
    <fieldset className="space-y-2" disabled={disabled}>
      <legend className="text-sm font-medium text-gray-700">Send these events</legend>
      {subscribable.map((event) => (
        <label key={event} className="flex items-center gap-2 text-sm text-gray-700">
          <input
            type="checkbox"
            checked={selected.includes(event)}
            onChange={(change) =>
              onChange(
                change.target.checked ? [...selected, event] : selected.filter((item) => item !== event),
              )
            }
          />
          {eventLabel(event)}
        </label>
      ))}
    </fieldset>
  )
}

interface IntegrationCardProps {
  status: IntegrationStatus
  subscribable: string[]
  canEdit: boolean
  onChanged: () => Promise<void>
  onFeedback: (feedback: Feedback) => void
}

function IntegrationCard({ status, subscribable, canEdit, onChanged, onFeedback }: IntegrationCardProps) {
  const [webhookUrl, setWebhookUrl] = useState('')
  const [events, setEvents] = useState<string[]>(status.events)
  const [busy, setBusy] = useState<string | null>(null)
  const locked = !canEdit || busy !== null
  const connected = status.status === 'connected'
  const isWebhook = status.auth === 'webhook_url'
  const isCrm = status.kind === 'crm'

  useEffect(() => {
    setEvents(status.events)
  }, [status.events])

  const run = async (label: string, action: () => Promise<string>) => {
    setBusy(label)
    onFeedback(null)
    try {
      const message = await action()
      await onChanged()
      onFeedback({ tone: 'success', text: message })
    } catch (error) {
      onFeedback({ tone: 'error', text: describeError(error, `${status.label}: the request failed.`) })
    } finally {
      setBusy(null)
    }
  }

  const connectOAuth = async () => {
    setBusy('connect')
    onFeedback(null)
    try {
      window.location.assign(await startOAuth(status.provider))
    } catch (error) {
      setBusy(null)
      onFeedback({ tone: 'error', text: describeError(error, `${status.label} could not be connected.`) })
    }
  }

  const saveUrl = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    await run('save-url', async () => {
      await saveWebhookUrl(status.provider, webhookUrl.trim())
      setWebhookUrl('')
      return `${status.label} is connected.`
    })
  }

  const saveEvents = () =>
    run('save-events', async () => {
      await saveNotificationEvents(status.provider, events)
      return 'Events saved.'
    })

  const test = () =>
    run('test', async () => {
      const result = await testIntegration(status.provider)
      return result.message
    })

  const sync = () =>
    run('sync', async () => {
      const result = await syncIntegration(status.provider)
      return result.message
    })

  const disconnect = () =>
    run('disconnect', async () => {
      const result = await disconnectIntegration(status.provider)
      return result.revoked_at_provider
        ? `${status.label} is disconnected and its access was revoked.`
        : `${status.label} is disconnected.`
    })

  return (
    <section aria-label={status.label}>
      <Card className="bg-white h-full">
        <CardHeader>
          <div className="flex items-start justify-between gap-4">
            <div>
              <CardTitle>{status.label}</CardTitle>
              <p className="mt-1 text-sm text-gray-600">{status.description}</p>
            </div>
            <span className={`rounded-full px-3 py-1 text-xs font-medium ${STATE_STYLES[status.status]}`}>
              {STATE_LABELS[status.status]}
            </span>
          </div>
        </CardHeader>

        <CardContent className="space-y-4">
          {connected && status.external_account && (
            <p className="text-sm text-gray-700">Account: {status.external_account}</p>
          )}
          {status.status === 'needs_reauth' && (
            <p className="text-sm text-red-700">
              {status.label} refused the saved authorization. Connect it again to resume.
            </p>
          )}
          {status.last_error && <p className="text-sm text-red-700">Last error: {status.last_error}</p>}
          {isCrm && connected && (
            <p className="text-sm text-gray-600">
              {status.linked_records ?? 0} linked contacts
              {status.last_synced_at ? `, last synced ${formatTimestamp(status.last_synced_at)}` : ', not synced yet'}
            </p>
          )}

          {status.auth === 'oauth' && !connected && (
            <div className="space-y-2">
              {status.available ? (
                <Button type="button" onClick={connectOAuth} disabled={locked}>
                  {status.status === 'needs_reauth' ? `Reconnect ${status.label}` : `Connect ${status.label}`}
                </Button>
              ) : (
                <p className="text-sm text-gray-600">
                  This server has no {status.label} app yet. The platform operator registers one before it can be connected.
                </p>
              )}
            </div>
          )}

          {isWebhook && (
            <form onSubmit={saveUrl} className="space-y-2" aria-label={`${status.label} webhook URL`}>
              <Label htmlFor={`${status.provider}-webhook`}>Incoming webhook URL</Label>
              <Input
                id={`${status.provider}-webhook`}
                type="url"
                value={webhookUrl}
                onChange={(event) => setWebhookUrl(event.target.value)}
                placeholder={status.provider === 'slack' ? 'https://hooks.slack.com/services/…' : 'https://…logic.azure.com/…'}
                disabled={locked}
                required
              />
              <Button type="submit" disabled={locked || webhookUrl.trim() === ''}>
                {connected ? 'Replace webhook URL' : 'Connect'}
              </Button>
            </form>
          )}

          {isWebhook && connected && (
            <div className="space-y-3">
              <EventChoices subscribable={subscribable} selected={events} disabled={locked} onChange={setEvents} />
              <Button type="button" variant="outline" onClick={saveEvents} disabled={locked}>
                Save events
              </Button>
            </div>
          )}

          {connected && (
            <div className="flex flex-wrap gap-2">
              <Button type="button" variant="outline" onClick={test} disabled={locked}>
                Test connection
              </Button>
              {isCrm && (
                <Button type="button" variant="outline" onClick={sync} disabled={locked}>
                  Sync contacts now
                </Button>
              )}
              <Button type="button" variant="outline" className="text-red-700" onClick={disconnect} disabled={locked}>
                Disconnect
              </Button>
            </div>
          )}
        </CardContent>
      </Card>
    </section>
  )
}

interface OutboundSectionProps {
  canEdit: boolean
  subscribable: string[]
  onFeedback: (feedback: Feedback) => void
}

function OutboundWebhooksSection({ canEdit, subscribable, onFeedback }: OutboundSectionProps) {
  const [endpoints, setEndpoints] = useState<OutboundWebhook[]>([])
  const [name, setName] = useState('')
  const [url, setUrl] = useState('')
  const [events, setEvents] = useState<string[]>([])
  const [revealed, setRevealed] = useState<{ id: string; secret: string } | null>(null)
  const [openId, setOpenId] = useState<string | null>(null)
  const [deliveries, setDeliveries] = useState<Delivery[]>([])
  const [busy, setBusy] = useState(false)
  const locked = !canEdit || busy

  const reload = async () => setEndpoints(await fetchOutboundWebhooks())

  useEffect(() => {
    let active = true
    fetchOutboundWebhooks()
      .then((items) => {
        if (active) setEndpoints(items)
      })
      .catch((error) => {
        if (active) onFeedback({ tone: 'error', text: describeError(error, 'Could not load webhook endpoints.') })
      })
    return () => {
      active = false
    }
  }, [onFeedback])

  const perform = async (action: () => Promise<string>) => {
    setBusy(true)
    onFeedback(null)
    try {
      const message = await action()
      await reload()
      onFeedback({ tone: 'success', text: message })
    } catch (error) {
      onFeedback({ tone: 'error', text: describeError(error, 'The webhook request failed.') })
    } finally {
      setBusy(false)
    }
  }

  const create = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    await perform(async () => {
      const created: CreatedOutboundWebhook = await createOutboundWebhook({ name: name.trim(), url: url.trim(), events })
      setRevealed({ id: created.id, secret: created.signing_secret })
      setName('')
      setUrl('')
      setEvents([])
      return 'Endpoint created. Copy its signing secret now; it is shown only once.'
    })
  }

  const rotate = (id: string) =>
    perform(async () => {
      const result = await rotateOutboundWebhookSecret(id)
      setRevealed({ id: result.id, secret: result.signing_secret })
      return 'A new signing secret was issued. Update the receiver before the old one stops working.'
    })

  const toggle = (endpoint: OutboundWebhook) =>
    perform(async () => {
      await updateOutboundWebhook(endpoint.id, { is_active: !endpoint.is_active })
      return endpoint.is_active ? 'Endpoint paused.' : 'Endpoint resumed.'
    })

  const remove = (id: string) =>
    perform(async () => {
      await deleteOutboundWebhook(id)
      if (openId === id) setOpenId(null)
      return 'Endpoint deleted. Its delivery history is kept for audit.'
    })

  const ping = (id: string) =>
    perform(async () => {
      const result = await testOutboundWebhook(id)
      return result.message
    })

  const showDeliveries = async (id: string) => {
    if (openId === id) {
      setOpenId(null)
      return
    }
    setOpenId(id)
    try {
      setDeliveries(await fetchDeliveries(id))
    } catch (error) {
      onFeedback({ tone: 'error', text: describeError(error, 'Could not load deliveries.') })
    }
  }

  return (
    <section aria-label="Outbound webhooks">
      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Outbound webhooks</CardTitle>
          <p className="mt-1 text-sm text-gray-600">
            Send signed events to Zapier or any HTTPS endpoint. Each request carries an X-VoiceDesk-Signature header.
          </p>
        </CardHeader>
        <CardContent className="space-y-6">
          {revealed && (
            <div role="status" className="rounded border border-amber-300 bg-amber-50 p-3 text-sm">
              <p className="font-medium">Signing secret (shown once)</p>
              <code className="mt-1 block break-all">{revealed.secret}</code>
              <Button type="button" variant="ghost" onClick={() => setRevealed(null)}>
                I have copied it
              </Button>
            </div>
          )}

          {endpoints.length === 0 && <p className="text-sm text-gray-600">No endpoints yet.</p>}
          <ul className="space-y-3">
            {endpoints.map((endpoint) => (
              <li key={endpoint.id} className="rounded border p-3 text-sm">
                <div className="flex flex-wrap items-center justify-between gap-2">
                  <div>
                    <p className="font-medium">{endpoint.name}</p>
                    <p className="text-gray-600">
                      {endpoint.url_host} · {endpoint.is_active ? 'Active' : 'Paused'} ·{' '}
                      {endpoint.events.map(eventLabel).join(', ')}
                    </p>
                  </div>
                  <div className="flex flex-wrap gap-2">
                    <Button type="button" variant="outline" onClick={() => ping(endpoint.id)} disabled={locked}>
                      Send test
                    </Button>
                    <Button type="button" variant="outline" onClick={() => toggle(endpoint)} disabled={locked}>
                      {endpoint.is_active ? 'Pause' : 'Resume'}
                    </Button>
                    <Button type="button" variant="outline" onClick={() => rotate(endpoint.id)} disabled={locked}>
                      Rotate secret
                    </Button>
                    <Button type="button" variant="outline" onClick={() => showDeliveries(endpoint.id)}>
                      {openId === endpoint.id ? 'Hide deliveries' : 'Deliveries'}
                    </Button>
                    <Button type="button" variant="outline" className="text-red-700" onClick={() => remove(endpoint.id)} disabled={locked}>
                      Delete
                    </Button>
                  </div>
                </div>
                {openId === endpoint.id && (
                  <table className="mt-3 w-full text-left text-xs">
                    <caption className="sr-only">Deliveries for {endpoint.name}</caption>
                    <thead>
                      <tr>
                        <th scope="col">Event</th>
                        <th scope="col">Status</th>
                        <th scope="col">Attempts</th>
                        <th scope="col">HTTP</th>
                        <th scope="col">When</th>
                      </tr>
                    </thead>
                    <tbody>
                      {deliveries.length === 0 && (
                        <tr>
                          <td colSpan={5}>No deliveries yet.</td>
                        </tr>
                      )}
                      {deliveries.map((delivery) => (
                        <tr key={delivery.id}>
                          <td>{delivery.event_type}</td>
                          <td>{delivery.status}</td>
                          <td>{delivery.attempts}</td>
                          <td>{delivery.response_status ?? '–'}</td>
                          <td>{formatTimestamp(delivery.created_at)}</td>
                        </tr>
                      ))}
                    </tbody>
                  </table>
                )}
              </li>
            ))}
          </ul>

          <form onSubmit={create} className="space-y-3" aria-label="New outbound webhook">
            <div className="space-y-1">
              <Label htmlFor="webhook-name">Name</Label>
              <Input id="webhook-name" value={name} onChange={(event) => setName(event.target.value)} disabled={locked} required />
            </div>
            <div className="space-y-1">
              <Label htmlFor="webhook-url">HTTPS URL</Label>
              <Input
                id="webhook-url"
                type="url"
                value={url}
                onChange={(event) => setUrl(event.target.value)}
                placeholder="https://hooks.example.com/voicedesk"
                disabled={locked}
                required
              />
            </div>
            <EventChoices subscribable={subscribable} selected={events} disabled={locked} onChange={setEvents} />
            <Button type="submit" disabled={locked || events.length === 0 || name.trim() === '' || url.trim() === ''}>
              Create endpoint
            </Button>
          </form>
        </CardContent>
      </Card>
    </section>
  )
}

export default function IntegrationsPage() {
  const [role, setRole] = useState<string | null>(null)
  const [items, setItems] = useState<IntegrationStatus[]>([])
  const [subscribable, setSubscribable] = useState<string[]>([])
  const [loadError, setLoadError] = useState<string | null>(null)
  const [feedback, setFeedback] = useState<Feedback>(null)

  const reload = async () => setItems(await fetchIntegrations())

  useEffect(() => {
    let active = true
    const callback = readCallbackResult()
    Promise.all([fetchRole(), fetchIntegrations(), fetchSubscribableEvents()])
      .then(([currentRole, integrations, events]) => {
        if (!active) return
        setRole(currentRole)
        setItems(integrations)
        setSubscribable(events)
        if (callback) {
          const label = integrations.find((item) => item.provider === callback.provider)?.label ?? 'The integration'
          setFeedback(
            callback.result === 'connected'
              ? { tone: 'success', text: `${label} is connected.` }
              : { tone: 'error', text: describeCallbackReason(callback.reason) },
          )
        }
      })
      .catch((error) => {
        if (active) setLoadError(describeError(error, 'Could not load integrations.'))
      })
    return () => {
      active = false
    }
  }, [])

  const canEdit = role !== null && CONFIG_ROLES.includes(role)

  if (loadError) {
    return (
      <div className="p-6">
        <p role="alert" className="text-red-700">
          {loadError}
        </p>
      </div>
    )
  }

  const calendars = items.filter((item) => item.kind === 'calendar')
  const notifications = items.filter((item) => item.kind === 'notification')
  const crms = items.filter((item) => item.kind === 'crm')

  return (
    <div className="space-y-8 p-6">
      <header>
        <h1 className="text-2xl font-semibold">Integrations</h1>
        <p className="mt-1 text-sm text-gray-600">
          Connect your calendar, team chat and CRM, and send events to your own systems.
        </p>
        {!canEdit && role !== null && (
          <p className="mt-2 text-sm text-gray-600">Only owners and managers can change integrations.</p>
        )}
      </header>

      {feedback && (
        <div role={feedback.tone === 'error' ? 'alert' : 'status'} className="rounded border p-3 text-sm">
          {feedback.text}
        </div>
      )}

      <div className="grid gap-6 md:grid-cols-2">
        {[...calendars, ...notifications, ...crms].map((status) => (
          <IntegrationCard
            key={status.provider}
            status={status}
            subscribable={subscribable}
            canEdit={canEdit}
            onChanged={reload}
            onFeedback={setFeedback}
          />
        ))}
      </div>

      <OutboundWebhooksSection canEdit={canEdit} subscribable={subscribable} onFeedback={setFeedback} />
    </div>
  )
}
