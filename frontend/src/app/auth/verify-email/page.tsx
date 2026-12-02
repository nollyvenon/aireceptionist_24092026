'use client'

import { Suspense, useEffect, useState } from 'react'
import { useSearchParams } from 'next/navigation'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

function Confirm() {
  const token = useSearchParams().get('token') ?? ''
  const [message, setMessage] = useState('Confirming your email...')

  useEffect(() => {
    if (!token) {
      setMessage('This link is missing its token.')
      return
    }
    api
      .post('/v1/auth/verify-email', { token })
      .then(() => setMessage('Your email is verified. You can close this page.'))
      .catch((err) => setMessage(errorDetail(err, 'The link is invalid or has expired.')))
  }, [token])

  return <p role="status" className="text-sm text-slate-200">{message}</p>
}

export default function VerifyEmailPage() {
  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-900 p-4">
      <Card className="w-full max-w-md bg-slate-800 border-slate-700">
        <CardHeader className="text-center">
          <CardTitle className="text-2xl text-white">Verify your email</CardTitle>
        </CardHeader>
        <CardContent>
          <Suspense fallback={null}>
            <Confirm />
          </Suspense>
        </CardContent>
      </Card>
    </div>
  )
}
