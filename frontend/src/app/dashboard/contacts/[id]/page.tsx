'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { useParams } from 'next/navigation'
import { Button } from '@/components/ui/button'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { canWrite } from '@/lib/roles'

type View = {
  contact: { first_name: string; last_name: string | null; email: string | null; phone: string | null; lead_status: string | null; is_active: boolean }
  company: { id: string; name: string } | null
  deals: { id: string; title: string; stage_key: string; status: string; amount: string | null; currency: string }[]
  open_tasks: { id: string; title: string; due_at: string | null }[]
  activities: { id: string; kind: string; subject: string | null; body: string | null; created_at: string | null }[]
  appointments: { id: string; title: string; start_time: string; status: string }[]
  calls: { id: string; direction: string; status: string; summary: string | null; started_at: string | null }[]
}

export default function CustomerPage() {
  const params = useParams<{ id: string }>()
  const contactId = params.id
  const { role } = useCurrentUser()
  const [view, setView] = useState<View | null>(null)
  const [note, setNote] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const response = await api.get(`/v1/contacts/${contactId}/360`)
    setView(response.data)
  }, [contactId])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'This customer could not be loaded.')))
  }, [load])

  const addNote = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    try {
      await api.post('/v1/activities', { kind: 'note', body: note, contact_id: contactId })
      setNote('')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The note could not be saved.'))
    }
  }

  if (!view) {
    return <p className="py-8 text-center text-gray-500">{error || 'Loading customer...'}</p>
  }

  const name = `${view.contact.first_name} ${view.contact.last_name ?? ''}`.trim()

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-gray-900">{name}</h1>

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Details</CardTitle>
        </CardHeader>
        <CardContent className="grid gap-2 text-sm md:grid-cols-2">
          <p>Email: {view.contact.email ?? '—'}</p>
          <p>Phone: {view.contact.phone ?? '—'}</p>
          <p>Lead status: {view.contact.lead_status ?? '—'}</p>
          <p>Company: {view.company?.name ?? '—'}</p>
          <p>Status: {view.contact.is_active ? 'Active' : 'Archived'}</p>
        </CardContent>
      </Card>

      <div className="grid gap-6 md:grid-cols-2">
        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Deals</CardTitle>
          </CardHeader>
          <CardContent>
            {view.deals.length === 0 ? (
              <p className="text-gray-500">No deals</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {view.deals.map((deal) => (
                  <li key={deal.id}>
                    {deal.title} · {deal.stage_key} · {deal.status}
                    {deal.amount ? ` · ${deal.amount} ${deal.currency}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Open tasks</CardTitle>
          </CardHeader>
          <CardContent>
            {view.open_tasks.length === 0 ? (
              <p className="text-gray-500">No open tasks</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {view.open_tasks.map((task) => (
                  <li key={task.id}>{task.title}</li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="bg-white md:col-span-2">
          <CardHeader>
            <CardTitle>Timeline</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {canWrite(role) && (
              <form onSubmit={addNote} className="space-y-2">
                <Label htmlFor="note-body">Add a note</Label>
                <textarea
                  id="note-body"
                  className="w-full rounded-md border p-2 text-sm"
                  rows={3}
                  maxLength={10000}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                  required
                />
                <Button type="submit">Save note</Button>
              </form>
            )}
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
            {view.activities.length === 0 ? (
              <p className="text-gray-500">Nothing recorded yet</p>
            ) : (
              <ul className="space-y-3 text-sm">
                {view.activities.map((item) => (
                  <li key={item.id} className="border-l-2 pl-3">
                    <span className="text-xs uppercase text-gray-500">{item.kind}</span>
                    <p className="text-gray-900">{item.subject ?? item.body}</p>
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Appointments</CardTitle>
          </CardHeader>
          <CardContent>
            {view.appointments.length === 0 ? (
              <p className="text-gray-500">No appointments</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {view.appointments.map((a) => (
                  <li key={a.id}>
                    {a.title} · {new Date(a.start_time).toLocaleString()} · {a.status}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>

        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Calls</CardTitle>
          </CardHeader>
          <CardContent>
            {view.calls.length === 0 ? (
              <p className="text-gray-500">No calls</p>
            ) : (
              <ul className="space-y-2 text-sm">
                {view.calls.map((c) => (
                  <li key={c.id}>
                    {c.direction} · {c.status}
                    {c.summary ? ` · ${c.summary}` : ''}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
