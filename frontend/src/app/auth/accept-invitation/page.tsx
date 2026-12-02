'use client'

import { Suspense, useState } from 'react'
import { useSearchParams, useRouter } from 'next/navigation'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

function AcceptForm() {
  const token = useSearchParams().get('token') ?? ''
  const router = useRouter()
  const [firstName, setFirstName] = useState('')
  const [lastName, setLastName] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState('')
  const [loading, setLoading] = useState(false)

  const handleSubmit = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    setLoading(true)
    try {
      const response = await api.post('/v1/auth/invitations/accept', {
        token,
        first_name: firstName,
        last_name: lastName,
        password,
      })
      localStorage.setItem('token', response.data.access_token)
      router.push('/dashboard')
    } catch (err) {
      setError(errorDetail(err, 'This invitation is invalid or has expired.'))
    } finally {
      setLoading(false)
    }
  }

  return (
    <form onSubmit={handleSubmit} className="space-y-4">
      <div className="space-y-2">
        <Label htmlFor="first" className="text-slate-200">First name</Label>
        <Input id="first" value={firstName} onChange={(e) => setFirstName(e.target.value)} required />
      </div>
      <div className="space-y-2">
        <Label htmlFor="last" className="text-slate-200">Last name</Label>
        <Input id="last" value={lastName} onChange={(e) => setLastName(e.target.value)} required />
      </div>
      <div className="space-y-2">
        <Label htmlFor="password" className="text-slate-200">Password</Label>
        <Input id="password" type="password" value={password} onChange={(e) => setPassword(e.target.value)} required minLength={8} />
      </div>
      <Button type="submit" className="w-full" disabled={loading || !token}>
        {loading ? 'Joining...' : 'Join workspace'}
      </Button>
      {!token && <p role="alert" className="text-sm text-red-400">This link is missing its token.</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}
    </form>
  )
}

export default function AcceptInvitationPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-900 p-4">
      <Card className="w-full max-w-md bg-slate-800 border-slate-700">
        <CardHeader className="text-center">
          <CardTitle className="text-2xl text-white">Accept your invitation</CardTitle>
        </CardHeader>
        <CardContent>
          <Suspense fallback={null}>
            <AcceptForm />
          </Suspense>
        </CardContent>
      </Card>
    </div>
  )
}
