'use client'

import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

interface AIDraftsStatus {
  enabled: boolean
  source: 'admin_panel' | 'environment_default'
}

/** Platform administrator switch for AI campaign drafting. Each workspace still connects its own OpenAI key. */
export default function AIDraftsSetup() {
  const [status, setStatus] = useState<AIDraftsStatus | null>(null)
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get<AIDraftsStatus>('/v1/admin/platform/ai-drafts')
      .then(({ data }) => setStatus(data))
      .catch(err => setError(errorDetail(err, 'Could not load the AI drafting switch.')))
  }, [])

  const toggle = async (enabled: boolean) => {
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const { data } = await api.put<AIDraftsStatus>('/v1/admin/platform/ai-drafts', { enabled })
      setStatus(data)
      setMessage(enabled ? 'AI drafting is switched on.' : 'AI drafting is switched off.')
    } catch (err) {
      setError(errorDetail(err, 'Could not change the AI drafting switch.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="bg-white">
      <CardHeader>
        <CardTitle>AI campaign drafting (platform administrator)</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-gray-500">
          Turns AI campaign drafting on or off for every workspace. Each workspace connects its own OpenAI key under
          Providers. Switching it off stops all drafting immediately.
        </p>
        {status && (
          <p className="text-sm" data-testid="ai-drafts-status">
            {status.enabled ? 'AI drafting is on.' : 'AI drafting is off.'}{' '}
            {status.source === 'environment_default'
              ? 'No administrator choice is saved yet, so the server default applies.'
              : 'Set by a platform administrator.'}
          </p>
        )}
        {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
        {message && <p className="text-sm text-green-700">{message}</p>}
        {status && (
          <Button type="button" disabled={busy} onClick={() => toggle(!status.enabled)}>
            {busy ? 'Saving...' : status.enabled ? 'Switch AI drafting off' : 'Switch AI drafting on'}
          </Button>
        )}
      </CardContent>
    </Card>
  )
}
