'use client'

import { ReactNode, useEffect, useState } from 'react'
import Link from 'next/link'
import { useRouter } from 'next/navigation'
import api, { errorDetail } from '@/lib/api'

const NAV_ITEMS = [
  { href: '/admin/tenants', label: 'Tenants' },
  { href: '/admin/plans', label: 'Plans' },
  { href: '/admin/feature-flags', label: 'Feature flags' },
  { href: '/admin/system-logs', label: 'System logs' },
  { href: '/admin/audit', label: 'Audit trail' },
  { href: '/admin/backups', label: 'Backups' },
]

type Access = 'checking' | 'allowed' | 'denied'

export default function AdminLayout({ children }: { children: ReactNode }) {
  const router = useRouter()
  const [access, setAccess] = useState<Access>('checking')
  const [message, setMessage] = useState('')

  // Client-side guard only. Every /api/v1/platform route enforces platform-admin access on the server.
  useEffect(() => {
    if (!localStorage.getItem('token')) {
      router.replace('/auth/login')
      return
    }
    api
      .get<{ role: string }>('/v1/auth/me')
      .then(({ data }) => {
        if (data.role === 'super_admin') {
          setAccess('allowed')
        } else {
          setMessage('This console is for VoiceDesk platform administrators.')
          setAccess('denied')
        }
      })
      .catch(err => {
        setMessage(errorDetail(err, 'Your access to the platform console could not be confirmed.'))
        setAccess('denied')
      })
  }, [router])

  if (access === 'checking') {
    return <p className="p-8 text-sm text-gray-600">Checking access…</p>
  }

  if (access === 'denied') {
    return (
      <div className="p-8 max-w-xl">
        <h1 className="text-xl font-semibold text-gray-900">Platform console</h1>
        <p className="mt-3 text-sm text-gray-700" role="alert">{message}</p>
        <Link href="/dashboard" className="mt-4 inline-block text-sm text-blue-700 underline">
          Back to your workspace
        </Link>
      </div>
    )
  }

  return (
    <div className="flex h-screen bg-background">
      <aside className="w-64 bg-slate-900 text-white shadow-lg overflow-y-auto">
        <div className="p-6 border-b border-slate-700">
          <h1 className="text-lg font-bold">VoiceDesk Platform</h1>
          <p className="text-xs text-slate-400 mt-1">Platform administration</p>
        </div>
        <nav aria-label="Platform console" className="p-4 space-y-1">
          {NAV_ITEMS.map(item => (
            <Link
              key={item.href}
              href={item.href}
              className="block px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
            >
              {item.label}
            </Link>
          ))}
        </nav>
        <div className="p-4">
          <Link href="/dashboard" className="block px-4 py-2 text-sm text-slate-300 hover:text-white">
            Back to workspace
          </Link>
        </div>
      </aside>
      <main className="flex-1 flex flex-col overflow-hidden">
        <div className="flex-1 overflow-y-auto p-8">{children}</div>
      </main>
    </div>
  )
}
