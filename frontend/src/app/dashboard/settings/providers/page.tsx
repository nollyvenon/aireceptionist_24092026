'use client'

import { FormEvent, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import {
  CONFIG_ROLES,
  ProviderState,
  ProviderStatus,
  describeError,
  disconnectProvider,
  fetchProviders,
  fetchRole,
  saveProvider,
  testProvider,
} from '@/lib/providers'

const STATUS_LABELS: Record<ProviderStatus, string> = {
  not_connected: 'Not connected',
  untested: 'Saved, not tested',
  connected: 'Connected',
  failed: 'Test failed',
}

const STATUS_STYLES: Record<ProviderStatus, string> = {
  not_connected: 'bg-gray-100 text-gray-700',
  untested: 'bg-amber-100 text-amber-800',
  connected: 'bg-green-100 text-green-800',
  failed: 'bg-red-100 text-red-800',
}

type Feedback = { tone: 'success' | 'error'; text: string } | null
type Busy = 'save' | 'test' | 'disconnect' | null

function formatTimestamp(value: string): string {
  return new Date(value).toLocaleString()
}

/** The card state after a disconnect: nothing saved, nothing tested. */
function asDisconnected(state: ProviderState): ProviderState {
  return {
    ...state,
    status: 'not_connected',
    configured: false,
    mode: null,
    last_tested_at: null,
    last_test_ok: null,
    last_test_message: null,
    updated_at: null,
  }
}

interface ProviderCardProps {
  state: ProviderState
  canEdit: boolean
  onUpdated: (next: ProviderState) => void
}

function ProviderCard({ state, canEdit, onUpdated }: ProviderCardProps) {
  // Secret values live only in this local state until they are saved, then they are cleared.
  const [values, setValues] = useState<Record<string, string>>({})
  const [busy, setBusy] = useState<Busy>(null)
  const [confirming, setConfirming] = useState(false)
  const [feedback, setFeedback] = useState<Feedback>(null)
  const locked = !canEdit || busy !== null

  const handleSave = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setBusy('save')
    setFeedback(null)
    const credentials = Object.fromEntries(
      state.fields.map((field) => [field.name, values[field.name] ?? '']),
    )
    try {
      onUpdated(await saveProvider(state.provider, credentials))
      setValues({})
      setFeedback({ tone: 'success', text: 'Saved. Test the connection to confirm it works.' })
    } catch (error) {
      setFeedback({ tone: 'error', text: describeError(error, 'Could not save these credentials.') })
    } finally {
      setBusy(null)
    }
  }

  const handleTest = async () => {
    setBusy('test')
    setFeedback(null)
    try {
      const next = await testProvider(state.provider)
      onUpdated(next)
      setFeedback({
        tone: next.status === 'connected' ? 'success' : 'error',
        text: next.last_test_message ?? 'The test finished.',
      })
    } catch (error) {
      setFeedback({ tone: 'error', text: describeError(error, 'The connection test could not run.') })
    } finally {
      setBusy(null)
    }
  }

  const handleDisconnect = async () => {
    setBusy('disconnect')
    setFeedback(null)
    try {
      await disconnectProvider(state.provider)
      onUpdated(asDisconnected(state))
      setConfirming(false)
      setFeedback({ tone: 'success', text: 'Disconnected. The saved credentials were removed.' })
    } catch (error) {
      setFeedback({ tone: 'error', text: describeError(error, 'Could not disconnect this provider.') })
    } finally {
      setBusy(null)
    }
  }

  return (
    <section aria-label={state.label}>
      <Card className="bg-white h-full">
        <CardHeader>
          <div className="flex items-start justify-between gap-4">
            <div>
              <CardTitle>{state.label}</CardTitle>
              <p className="mt-1 text-sm text-gray-600">{state.description}</p>
            </div>
            <div className="flex flex-col items-end gap-2">
              <span className={`rounded-full px-3 py-1 text-xs font-medium ${STATUS_STYLES[state.status]}`}>
                {STATUS_LABELS[state.status]}
              </span>
              {state.mode && (
                <span className="text-xs text-gray-600">{state.mode === 'live' ? 'Live mode' : 'Test mode'}</span>
              )}
            </div>
          </div>
        </CardHeader>

        <CardContent className="space-y-5">
          {state.last_tested_at && (
            <p className="text-sm text-gray-600">
              {state.last_test_message}{' '}
              <span className="text-gray-400">({formatTimestamp(state.last_tested_at)})</span>
            </p>
          )}

          <form onSubmit={handleSave} className="space-y-4">
            {state.fields.map((field) => {
              const id = `${state.provider}-${field.name}`
              return (
                <div key={field.name} className="space-y-2">
                  <Label htmlFor={id}>{field.label}</Label>
                  <Input
                    id={id}
                    name={field.name}
                    type={field.secret ? 'password' : 'text'}
                    autoComplete="off"
                    spellCheck={false}
                    value={values[field.name] ?? ''}
                    onChange={(event) => setValues((current) => ({ ...current, [field.name]: event.target.value }))}
                    placeholder={state.configured && field.secret ? 'Saved. Enter a new value to replace it.' : ''}
                    disabled={locked}
                  />
                  <p className="text-xs text-gray-500">{field.hint}</p>
                </div>
              )
            })}

            <div className="flex flex-wrap gap-3">
              <Button type="submit" disabled={locked} className="bg-blue-600 hover:bg-blue-700">
                {busy === 'save' ? 'Saving...' : 'Save credentials'}
              </Button>
              <Button type="button" variant="outline" disabled={locked || !state.configured} onClick={handleTest}>
                {busy === 'test' ? 'Testing...' : 'Test connection'}
              </Button>
            </div>
          </form>

          {state.configured &&
            (confirming ? (
              <div className="space-y-3 rounded-lg border border-red-200 bg-red-50 p-4">
                <p className="text-sm text-red-800">
                  Remove the saved {state.label} credentials? The receptionist will stop using this account.
                </p>
                <div className="flex gap-3">
                  <Button
                    type="button"
                    disabled={locked}
                    onClick={handleDisconnect}
                    className="bg-red-600 hover:bg-red-700"
                  >
                    {busy === 'disconnect' ? 'Removing...' : 'Confirm disconnect'}
                  </Button>
                  <Button type="button" variant="outline" disabled={locked} onClick={() => setConfirming(false)}>
                    Cancel
                  </Button>
                </div>
              </div>
            ) : (
              <Button type="button" variant="outline" disabled={locked} onClick={() => setConfirming(true)}>
                Disconnect
              </Button>
            ))}

          {feedback && (
            <p
              role={feedback.tone === 'error' ? 'alert' : 'status'}
              className={`text-sm ${feedback.tone === 'error' ? 'text-red-700' : 'text-green-700'}`}
            >
              {feedback.text}
            </p>
          )}
        </CardContent>
      </Card>
    </section>
  )
}

export default function ProvidersPage() {
  const [providers, setProviders] = useState<ProviderState[]>([])
  const [role, setRole] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)
  const [loadError, setLoadError] = useState<string | null>(null)

  useEffect(() => {
    let active = true
    const load = async () => {
      try {
        const currentRole = await fetchRole()
        if (!active) return
        setRole(currentRole)
        // The list is only requested for roles the API allows, so other roles get no provider data.
        if (CONFIG_ROLES.includes(currentRole)) {
          const items = await fetchProviders()
          if (active) setProviders(items)
        }
      } catch (error) {
        if (active) setLoadError(describeError(error, 'Could not load provider connections.'))
      } finally {
        if (active) setLoading(false)
      }
    }
    void load()
    return () => {
      active = false
    }
  }, [])

  const canEdit = role !== null && CONFIG_ROLES.includes(role)

  const handleUpdated = (next: ProviderState) => {
    setProviders((current) => current.map((item) => (item.provider === next.provider ? next : item)))
  }

  return (
    <div>
      <h1 className="text-3xl font-bold text-gray-900 mb-2">Providers</h1>
      <p className="text-gray-600 mb-8 max-w-3xl">
        Connect the accounts your AI receptionist uses. Each workspace uses its own accounts. Secrets are
        encrypted at rest and are never shown again after you save them.
      </p>

      {loading && <p className="text-gray-500">Loading providers...</p>}

      {loadError && (
        <p role="alert" className="mb-6 rounded-lg bg-red-50 p-4 text-sm text-red-800">
          {loadError}
        </p>
      )}

      {!loading && !loadError && !canEdit && (
        <p role="status" className="rounded-lg bg-amber-50 p-4 text-sm text-amber-900">
          Only workspace owners and managers can view or change provider connections.
        </p>
      )}

      {canEdit && (
        <div className="grid grid-cols-1 gap-6 xl:grid-cols-2">
          {providers.map((state) => (
            <ProviderCard key={state.provider} state={state} canEdit={canEdit} onUpdated={handleUpdated} />
          ))}
        </div>
      )}
    </div>
  )
}
