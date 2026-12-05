'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, FeatureFlag } from '@/lib/admin'

const KEY_PATTERN = /^[a-z][a-z0-9_.]{2,63}$/
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

export default function FeatureFlagsPage() {
  const [flags, setFlags] = useState<FeatureFlag[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [newKey, setNewKey] = useState('')
  const [newDescription, setNewDescription] = useState('')
  const [newEnabled, setNewEnabled] = useState(false)
  const [overrideKey, setOverrideKey] = useState('')
  const [overrideTenant, setOverrideTenant] = useState('')
  const [overrideEnabled, setOverrideEnabled] = useState(true)

  const load = useCallback(async () => {
    try {
      const list = await adminApi.listFlags()
      setFlags(list)
      setOverrideKey(current => current || list[0]?.key || '')
    } catch (err) {
      setError(errorDetail(err, 'The feature flags could not be loaded.'))
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const run = async (action: () => Promise<unknown>, success: string, failure: string) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      setNotice(success)
      await load()
      return true
    } catch (err) {
      setError(errorDetail(err, failure))
      return false
    } finally {
      setBusy(false)
    }
  }

  const createFlag = async (event: FormEvent) => {
    event.preventDefault()
    if (!KEY_PATTERN.test(newKey)) {
      setError('A flag key is 3 to 64 lowercase letters, digits, dots or underscores, starting with a letter.')
      return
    }
    const saved = await run(
      () => adminApi.upsertFlag(newKey, newEnabled, newDescription.trim()),
      `Flag ${newKey} saved.`,
      'The flag could not be saved.',
    )
    if (saved) {
      setNewKey('')
      setNewDescription('')
      setNewEnabled(false)
    }
  }

  const addOverride = async (event: FormEvent) => {
    event.preventDefault()
    if (!UUID_PATTERN.test(overrideTenant.trim())) {
      setError('Enter the tenant id as a UUID.')
      return
    }
    const saved = await run(
      () => adminApi.setOverride(overrideKey, overrideTenant.trim(), overrideEnabled),
      `Override saved for ${overrideKey}.`,
      'The override could not be saved.',
    )
    if (saved) setOverrideTenant('')
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Feature flags</h1>
        <p className="text-sm text-gray-600">
          A flag has a global value. A workspace override replaces it for that workspace only.
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}

      <Card>
        <CardHeader>
          <CardTitle>Flags</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {flags.length === 0 && <p className="text-sm text-gray-600">No flags are defined yet.</p>}
          {flags.map(flag => (
            <div key={flag.key} className="rounded-md border border-gray-200 p-4 space-y-3">
              <div className="flex flex-wrap items-center justify-between gap-3">
                <div>
                  <div className="font-mono text-sm font-semibold text-gray-900">{flag.key}</div>
                  <div className="text-sm text-gray-600">{flag.description || 'No description'}</div>
                </div>
                <div className="flex items-center gap-3">
                  <span className="text-sm">{flag.is_enabled ? 'On for everyone' : 'Off for everyone'}</span>
                  <Button
                    variant="outline"
                    disabled={busy}
                    onClick={() =>
                      run(
                        () => adminApi.upsertFlag(flag.key, !flag.is_enabled),
                        `Flag ${flag.key} is now ${flag.is_enabled ? 'off' : 'on'} globally.`,
                        'The flag could not be changed.',
                      )
                    }
                  >
                    {flag.is_enabled ? 'Turn off' : 'Turn on'}
                  </Button>
                </div>
              </div>
              {flag.overrides.length > 0 && (
                <ul className="space-y-1 text-sm">
                  {flag.overrides.map(override => (
                    <li key={override.tenant_id} className="flex items-center justify-between">
                      <span className="font-mono text-xs">{override.tenant_id}</span>
                      <span className="flex items-center gap-3">
                        <span>{override.is_enabled ? 'On' : 'Off'}</span>
                        <button
                          type="button"
                          className="text-red-700 underline disabled:opacity-50"
                          disabled={busy}
                          onClick={() =>
                            run(
                              () => adminApi.removeOverride(flag.key, override.tenant_id),
                              `Override removed for ${flag.key}.`,
                              'The override could not be removed.',
                            )
                          }
                        >
                          Remove override
                        </button>
                      </span>
                    </li>
                  ))}
                </ul>
              )}
            </div>
          ))}
        </CardContent>
      </Card>

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Add or update a flag</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={createFlag} className="space-y-3">
              <div>
                <Label htmlFor="flag-key">Key</Label>
                <Input id="flag-key" value={newKey} onChange={e => setNewKey(e.target.value)} placeholder="new_checkout" />
              </div>
              <div>
                <Label htmlFor="flag-description">Description</Label>
                <Input
                  id="flag-description"
                  value={newDescription}
                  onChange={e => setNewDescription(e.target.value)}
                  maxLength={500}
                />
              </div>
              <label className="flex items-center gap-2 text-sm">
                <input type="checkbox" checked={newEnabled} onChange={e => setNewEnabled(e.target.checked)} />
                On for everyone
              </label>
              <Button type="submit" disabled={busy}>Save flag</Button>
            </form>
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Workspace override</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={addOverride} className="space-y-3">
              <div>
                <Label htmlFor="override-flag">Flag</Label>
                <select
                  id="override-flag"
                  className="block h-10 w-full rounded-md border border-gray-300 px-3 text-sm"
                  value={overrideKey}
                  onChange={e => setOverrideKey(e.target.value)}
                >
                  {flags.map(flag => (
                    <option key={flag.key} value={flag.key}>{flag.key}</option>
                  ))}
                </select>
              </div>
              <div>
                <Label htmlFor="override-tenant">Tenant id</Label>
                <Input
                  id="override-tenant"
                  value={overrideTenant}
                  onChange={e => setOverrideTenant(e.target.value)}
                  placeholder="00000000-0000-0000-0000-000000000000"
                />
              </div>
              <div>
                <Label htmlFor="override-value">Value for this workspace</Label>
                <select
                  id="override-value"
                  className="block h-10 w-full rounded-md border border-gray-300 px-3 text-sm"
                  value={overrideEnabled ? 'on' : 'off'}
                  onChange={e => setOverrideEnabled(e.target.value === 'on')}
                >
                  <option value="on">On</option>
                  <option value="off">Off</option>
                </select>
              </div>
              <Button type="submit" disabled={busy || overrideKey === ''}>Save override</Button>
            </form>
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
