'use client'

import { Suspense, useState } from 'react'
import { useSearchParams, useRouter } from 'next/navigation'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

function ResetForm() {
  const params = useSearchParams()
  const router = useRouter()
  const token = params.get('token') ?? ''
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      await api.post('/v1/auth/password/reset', { token, new_password: password })
      router.push('/auth/login')
    } catch (err) {
      setError(errorDetail(err, 'The link is invalid or has expired.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="password" className="text-slate-200">New password</Label>
        <Input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
        <p className="text-xs text-slate-400">At least 8 characters, with an uppercase letter and a number.</p>
      </div>
      <Button type="submit" className="w-full" disabled={loading || !token}>
        {loading ? 'Saving...' : 'Set new password'}
      </Button>
      {!token && <p role="alert" className="text-sm text-red-400">This link is missing its token.</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    </form>
  )
}

export default function ResetPasswordPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-900 p-4">
      <Card className="w-full max-w-md bg-slate-800 border-slate-700">
        <CardHeader className="text-center">
          <CardTitle className="text-2xl text-white">Choose a new password</CardTitle>
        </CardHeader>
        <CardContent>
          <Suspense fallback={null}>
            <ResetForm />
          </Suspense>
        </CardContent>
      </Card>
    </div>
  )
}
