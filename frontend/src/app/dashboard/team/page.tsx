'use client'

import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { canManageMembers } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Member = { id: string; email: string; first_name: string; last_name: string; role: string; is_active: boolean }
type Invitation = { id: string; email: string; role: string; expires_at: string }

const ROLES = ['manager', 'receptionist', 'sales', 'support', 'viewer']

export default function TeamPage() {
  const { role: currentRole } = useCurrentUser()
  const canManage = canManageMembers(currentRole)
  const [members, setMembers] = useState<Member[]>([])
  const [invitations, setInvitations] = useState<Invitation[]>([])
  const [email, setEmail] = useState('')
  const [role, setRole] = useState('viewer')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const [team, invites] = await Promise.all([api.get('/v1/users'), api.get('/v1/users/invitations').catch(() => ({ data: [] }))])
    setMembers(team.data)
    setInvitations(invites.data)
  }, [])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'Could not load the team.')))
  }, [load])

  const invite = async (e: React.FormEvent) => {
    e.preventDefault()
    setError('')
    try {
      await api.post('/v1/users/invitations', { email, role })
      setMessage(`Invitation sent to ${email}.`)
      setEmail('')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The invitation could not be sent.'))
    }
  }

  const revoke = async (id: string) => {
    await api.delete(`/v1/users/invitations/${id}`)
    await load()
  }

  const changeRole = async (id: string, next: string) => {
    setError('')
    try {
      await api.patch(`/v1/users/${id}/role`, { role: next })
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The role could not be changed.'))
    }
  }

  const setActive = async (id: string, active: boolean) => {
    setError('')
    try {
      await api.patch(`/v1/users/${id}/active`, { is_active: active })
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The member could not be updated.'))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-white">Team</h1>

      {canManage && (
        <Card className="bg-slate-800 border-slate-700">
          <CardHeader><CardTitle className="text-white">Invite someone</CardTitle></CardHeader>
          <CardContent>
            <form onSubmit={invite} className="flex flex-wrap items-end gap-3">
              <div className="space-y-2">
                <Label htmlFor="invite-email" className="text-slate-200">Email</Label>
                <Input id="invite-email" type="email" value={email} onChange={(e) => setEmail(e.target.value)} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="invite-role" className="text-slate-200">Role</Label>
                <select id="invite-role" value={role} onChange={(e) => setRole(e.target.value)} className="h-10 rounded-md bg-slate-900 text-white px-3">
                  {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
                </select>
              </div>
              <Button type="submit">Send invitation</Button>
            </form>
            {message && <p role="status" className="mt-3 text-sm text-slate-200">{message}</p>}
            {error && <p role="alert" className="mt-3 text-sm text-red-400">{error}</p>}
          </CardContent>
        </Card>
      )}

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Members</CardTitle></CardHeader>
        <CardContent>
          <ul className="divide-y divide-slate-700">
            {members.map((m) => (
              <li key={m.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-slate-200">
                <span>{m.first_name} {m.last_name} · {m.email}</span>
                <span className="flex items-center gap-2">
                  <select aria-label={`Role for ${m.email}`} value={m.role} onChange={(e) => changeRole(m.id, e.target.value)} className="h-9 rounded-md bg-slate-900 text-white px-2" disabled={!canManage || m.role === 'tenant_owner'}>
                    {m.role === 'tenant_owner' && <option value="tenant_owner">tenant_owner</option>}
                    {ROLES.map((r) => <option key={r} value={r}>{r}</option>)}
                  </select>
                  {canManage && (
                    <Button variant="outline" onClick={() => setActive(m.id, !m.is_active)}>
                      {m.is_active ? 'Deactivate' : 'Reactivate'}
                    </Button>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Pending invitations</CardTitle></CardHeader>
        <CardContent>
          {invitations.length === 0 && <p className="text-sm text-slate-400">No pending invitations.</p>}
          <ul className="divide-y divide-slate-700">
            {invitations.map((inv) => (
              <li key={inv.id} className="flex items-center justify-between py-3 text-slate-200">
                <span>{inv.email} · {inv.role}</span>
                {canManage && <Button variant="outline" onClick={() => revoke(inv.id)}>Revoke</Button>}
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
