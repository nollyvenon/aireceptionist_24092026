'use client'

import { useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

export default function SecurityPage() {
  const [setup, setSetup] = useState<{ secret: string; otpauth_uri: string } | null>(null)
  const [code, setCode] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const startSetup = async () => {
    setError('')
    try {
      const response = await api.post('/v1/auth/mfa/setup')
      setSetup(response.data)
      setMessage('Add the key to your authenticator app, then enter the 6-digit code it shows.')
    } catch (err) {
      setError(errorDetail(err, 'Two-factor setup could not start.'))
    }
  }

  const enable = async () => {
    setError('')
    try {
      await api.post('/v1/auth/mfa/enable', { code })
      setSetup(null)
      setCode('')
      setMessage('Two-factor authentication is on.')
    } catch (err) {
      setError(errorDetail(err, 'That code was not accepted.'))
    }
  }

  const disable = async () => {
    setError('')
    try {
      await api.post('/v1/auth/mfa/disable', { code })
      setCode('')
      setMessage('Two-factor authentication is off.')
    } catch (err) {
      setError(errorDetail(err, 'That code was not accepted.'))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-white">Security</h1>
      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Two-factor authentication</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          {!setup && <Button onClick={startSetup}>Set up with an authenticator app</Button>}
          {setup && (
            <div className="space-y-2 text-slate-200">
              <p className="text-sm">Secret key: <code className="font-mono">{setup.secret}</code></p>
              <p className="text-xs text-slate-400 break-all">{setup.otpauth_uri}</p>
            </div>
          )}
          <div className="flex flex-wrap items-end gap-3">
            <div className="space-y-2">
              <Label htmlFor="mfa-code" className="text-slate-200">6-digit code</Label>
              <Input id="mfa-code" inputMode="numeric" maxLength={6} value={code} onChange={(e) => setCode(e.target.value)} />
            </div>
            {setup && <Button type="button" onClick={enable}>Turn on</Button>}
            <Button type="button" variant="outline" onClick={disable}>Turn off</Button>
          </div>
          {message && <p role="status" className="text-sm text-slate-200">{message}</p>}
          {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
        </CardContent>
      </Card>
    </div>
  )
}
