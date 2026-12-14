'use client'

import { useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

interface GoogleOAuthStatus {
  configured: boolean
  client_id: string | null
  client_secret_set: boolean
}

/** Platform administrator setup for Google sign-in. The secret is write-only: it is never shown again. */
export default function GoogleSignInSetup() {
  const [status, setStatus] = useState<GoogleOAuthStatus | null>(null)
  const [clientId, setClientId] = useState('')
  const [clientSecret, setClientSecret] = useState('')
  const [busy, setBusy] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get<GoogleOAuthStatus>('/v1/admin/platform/google-oauth')
      .then(({ data }) => {
        setStatus(data)
        setClientId(data.client_id ?? '')
      })
      .catch(err => setError(errorDetail(err, 'Could not load the Google sign-in settings.')))
  }, [])

  const save = async (e: React.FormEvent) => {
    e.preventDefault()
    setBusy(true)
    setMessage('')
    setError('')
    try {
      const { data } = await api.put<GoogleOAuthStatus>('/v1/admin/platform/google-oauth', {
        client_id: clientId,
        client_secret: clientSecret,
      })
      setStatus(data)
      setClientSecret('')
      setMessage('Google sign-in settings saved.')
    } catch (err) {
      setError(errorDetail(err, 'Could not save the Google sign-in settings.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <Card className="bg-white">
      <CardHeader>
        <CardTitle>Google sign-in (platform administrator)</CardTitle>
      </CardHeader>
      <CardContent className="space-y-4">
        <p className="text-sm text-gray-500">
          Enter the OAuth client from the Google Cloud console. Add{' '}
          <code>/api/v1/auth/google/callback</code> under the public address of this app as an authorised redirect URI.
          A first-time Google sign-in creates a new workspace.
        </p>
        {status && (
          <p className="text-sm" data-testid="google-status">
            {status.configured
              ? `Configured. Client ID ${status.client_id}. Client secret ${status.client_secret_set ? 'saved' : 'missing'}.`
              : 'Not configured. The Google sign-in button stays hidden until this is saved.'}
          </p>
        )}
        <form onSubmit={save} className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="google-client-id">Client ID</Label>
            <Input
              id="google-client-id"
              value={clientId}
              onChange={e => setClientId(e.target.value)}
              placeholder="123456789-abc.apps.googleusercontent.com"
              required
            />
          </div>
          <div className="space-y-2">
            <Label htmlFor="google-client-secret">Client secret</Label>
            <Input
              id="google-client-secret"
              type="password"
              autoComplete="off"
              value={clientSecret}
              onChange={e => setClientSecret(e.target.value)}
              placeholder="Enter the client secret (required on every save)"
              required
            />
          </div>
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          {message && <p className="text-sm text-green-700">{message}</p>}
          <Button type="submit" disabled={busy}>
            {busy ? 'Saving...' : 'Save Google Settings'}
          </Button>
        </form>
      </CardContent>
    </Card>
  )
}
