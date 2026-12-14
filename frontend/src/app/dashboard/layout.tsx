'use client'
import api from '@/lib/api'

import { ReactNode, useEffect, useState } from 'react'
import Link from 'next/link'
import { usePathname, useRouter } from 'next/navigation'
import { Button } from '@/components/ui/button'
import { FeatureKey, featureForPath, isFeatureEnabled } from '@/lib/features'
import { CONFIG_ROLES, MEMBER_MANAGE_ROLES } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface MenuItem {
  href: string
  label: string
  icon: string
  feature?: FeatureKey
  // When set, only these roles see the entry. The API enforces the same rule.
  roles?: readonly string[]
}

// Entries with a feature flag are hidden until their page exists.
const MENU_ITEMS: MenuItem[] = [
  { href: '/dashboard', label: 'Dashboard', icon: '📊' },
  { href: '/dashboard/calls', label: 'Calls', icon: '📞' },
  { href: '/dashboard/contacts', label: 'Contacts', icon: '👥' },
  { href: '/dashboard/appointments', label: 'Appointments', icon: '📅' },
  { href: '/dashboard/agents', label: 'AI Agents', icon: '🤖' },
  { href: '/dashboard/knowledge-base', label: 'Knowledge Base', icon: '📚', feature: 'knowledgeBase' },
  { href: '/dashboard/automations', label: 'Automations', icon: '⚙️', feature: 'automations' },
  { href: '/dashboard/analytics', label: 'Analytics', icon: '📈', feature: 'analytics' },
  { href: '/dashboard/companies', label: 'Companies', icon: '🏢', feature: 'crm' },
  { href: '/dashboard/leads', label: 'Leads', icon: '🎯', feature: 'crm' },
  { href: '/dashboard/pipeline', label: 'Pipeline', icon: '💼', feature: 'crm' },
  { href: '/dashboard/tasks', label: 'Tasks', icon: '✅', feature: 'crm' },
  { href: '/dashboard/inbox', label: 'Inbox', icon: '💬', feature: 'messaging' },
  { href: '/dashboard/campaigns', label: 'Campaigns', icon: '📣', feature: 'messaging' },
  { href: '/dashboard/settings', label: 'Settings', icon: '⚙️' },
  { href: '/dashboard/team', label: 'Team', icon: '👥', roles: MEMBER_MANAGE_ROLES },
  { href: '/dashboard/settings/security', label: 'Security', icon: '🔐' },
  { href: '/dashboard/settings/providers', label: 'Providers', icon: '🔌', roles: CONFIG_ROLES },
]

// Shown in place of a page whose feature flag is off. Its data calls are never made.
function FeatureDisabledNotice() {
  return (
    <section
      role="status"
      data-testid="feature-disabled"
      className="max-w-xl mx-auto mt-16 rounded-lg bg-white p-8 shadow text-center"
    >
      <h2 className="text-xl font-semibold text-gray-800">This feature is not enabled</h2>
      <p className="mt-3 text-gray-600">
        This part of VoiceDesk is turned off for this installation. Ask your administrator to enable it.
      </p>
      <Link href="/dashboard" className="mt-6 inline-block text-blue-600 hover:underline">
        Back to dashboard
      </Link>
    </section>
  )
}

export default function DashboardLayout({ children }: { children: ReactNode }) {
  const router = useRouter()
  const pathname = usePathname()
  const [authorized, setAuthorized] = useState(false)
  const { role } = useCurrentUser()
  const gatedFeature = featureForPath(pathname)
  const featureOff = gatedFeature !== null && !isFeatureEnabled(gatedFeature)

  // Client-side guard: send visitors without a stored token to sign-in.
  // The API still enforces authentication on every request.
  useEffect(() => {
    if (!localStorage.getItem('token')) {
      router.replace('/auth/login')
      return
    }
    setAuthorized(true)
  }, [router])

  const handleLogout = async () => {
    // Ends every session on the server; the local token is forgotten even if the call fails.
    try {
      await api.post('/v1/auth/logout')
    } catch {
      // The token is cleared below either way.
    } finally {
      localStorage.removeItem('token')
      router.push('/auth/login')
    }
  }

  if (!authorized) {
    return null
  }

  const visibleItems = MENU_ITEMS.filter(
    item =>
      (!item.feature || isFeatureEnabled(item.feature)) &&
      (!item.roles || (role !== null && item.roles.includes(role))),
  )

  return (
    <div className="flex h-screen bg-background">
      {/* Sidebar */}
      <aside className="w-64 bg-slate-800 text-white shadow-lg overflow-y-auto">
        <div className="p-6 border-b border-slate-700">
          <h1 className="text-2xl font-bold flex items-center gap-2">
            <span>🎙️</span> VoiceDesk
          </h1>
        </div>

        <nav className="p-4 space-y-2">
          {visibleItems.map(item => (
            <Link
              key={item.href}
              href={item.href}
              className="flex items-center gap-3 px-4 py-2 rounded-lg hover:bg-slate-700 transition-colors"
            >
              <span>{item.icon}</span>
              <span>{item.label}</span>
            </Link>
          ))}
        </nav>

        <div className="absolute bottom-4 left-4 right-4">
          <Button
            onClick={handleLogout}
            className="w-full bg-red-600 hover:bg-red-700 text-white"
          >
            Logout
          </Button>
        </div>
      </aside>

      {/* Main Content */}
      <main className="flex-1 flex flex-col overflow-hidden">
        {/* Top Bar */}
        <header className="bg-white border-b border-gray-200 px-8 py-4 flex justify-between items-center">
          <div className="flex items-center gap-4">
            <h2 className="text-xl font-semibold text-gray-800">VoiceDesk AI</h2>
          </div>
          <div className="flex items-center gap-4">
            <span className="text-sm text-gray-600">Logged in</span>
          </div>
        </header>

        {/* Content Area */}
        <div className="flex-1 overflow-y-auto p-8">
          {featureOff ? <FeatureDisabledNotice /> : children}
        </div>
      </main>
    </div>
  )
}
