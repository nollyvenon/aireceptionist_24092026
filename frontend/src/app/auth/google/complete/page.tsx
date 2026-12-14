'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'

/**
 * Receives the tokens from a Google sign-in. The backend puts them in the URL fragment, which browsers
 * never send to a server; this page stores the access token the same way password login does, removes
 * the fragment from the address bar, and continues to the dashboard.
 */
export default function GoogleCompletePage() {
  const router = useRouter()
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    const params = new URLSearchParams(window.location.hash.replace(/^#/, ''))
    const accessToken = params.get('access_token')
    window.history.replaceState(null, '', window.location.pathname)
    if (!accessToken) {
      setFailed(true)
      return
    }
    localStorage.setItem('token', accessToken)
    router.replace('/dashboard')
  }, [router])

  return (
    <div className="min-h-screen flex items-center justify-center bg-slate-900 p-4 text-white">
      {failed ? (
        <div role="alert" className="text-center">
          <p className="mb-4">The Google sign-in did not complete.</p>
          <Link href="/auth/login" className="text-blue-400 hover:text-blue-300">
            Back to sign in
          </Link>
        </div>
      ) : (
        <p>Signing you in…</p>
      )}
    </div>
  )
}
