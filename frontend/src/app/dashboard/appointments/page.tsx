'use client'

import { FormEvent, useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'
import { canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface Appointment {
  id: string
  title: string
  contact_id: string
  start_time: string
  end_time: string
  status: string
}

interface ContactOption {
  id: string
  first_name: string
  last_name: string
}

const EMPTY_FORM = { contact_id: '', title: '', start: '', end: '', description: '' }

export default function AppointmentsPage() {
  const { role } = useCurrentUser()
  const [appointments, setAppointments] = useState<Appointment[]>([])
  const [contacts, setContacts] = useState<ContactOption[]>([])
  const [loading, setLoading] = useState(true)
  const [form, setForm] = useState(EMPTY_FORM)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = async () => {
    const [appointmentList, contactList] = await Promise.all([
      api.get('/v1/appointments?page=1&page_size=50'),
      api.get('/v1/contacts?page=1&page_size=100'),
    ])
    setAppointments(appointmentList.data.items || [])
    setContacts(contactList.data.items || [])
  }

  useEffect(() => {
    load()
      .catch((err) => {
        console.error('Failed to fetch appointments:', err)
      })
      .finally(() => setLoading(false))
    // load() only reads the API; it is stable for the lifetime of the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      await api.post('/v1/appointments', {
        contact_id: form.contact_id,
        title: form.title,
        start_time: new Date(form.start).toISOString(),
        end_time: new Date(form.end).toISOString(),
        ...(form.description.trim() ? { description: form.description.trim() } : {}),
      })
      setForm(EMPTY_FORM)
      setMessage('Appointment booked.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The appointment could not be saved.'))
    }
  }

  const update = (field: keyof typeof EMPTY_FORM) => (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) =>
    setForm({ ...form, [field]: e.target.value })

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Appointments</h1>
        {canWrite(role) && (
          <Button
            className="bg-blue-600 hover:bg-blue-700"
            onClick={() => document.getElementById('apt-title')?.focus()}
          >
            + New Appointment
          </Button>
        )}
      </div>

      {canWrite(role) && (
        <Card className="bg-white mb-8">
          <CardHeader>
            <CardTitle>Book an appointment</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="grid gap-3 md:grid-cols-3">
              <div className="space-y-2">
                <Label htmlFor="apt-contact">Contact</Label>
                <select
                  id="apt-contact"
                  required
                  value={form.contact_id}
                  onChange={update('contact_id')}
                  className="h-10 w-full rounded-md border px-3"
                >
                  <option value="">Choose a contact</option>
                  {contacts.map((c) => (
                    <option key={c.id} value={c.id}>
                      {c.first_name} {c.last_name}
                    </option>
                  ))}
                </select>
              </div>
              <div className="space-y-2">
                <Label htmlFor="apt-title">Title</Label>
                <Input id="apt-title" value={form.title} onChange={update('title')} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="apt-description">Notes</Label>
                <Input id="apt-description" value={form.description} onChange={update('description')} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="apt-start">Starts</Label>
                <Input id="apt-start" type="datetime-local" value={form.start} onChange={update('start')} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="apt-end">Ends</Label>
                <Input id="apt-end" type="datetime-local" value={form.end} onChange={update('end')} required />
              </div>
              <div className="flex items-end">
                <Button type="submit">Save appointment</Button>
              </div>
            </form>
            {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
            {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Upcoming & Past Appointments</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-center py-8 text-gray-500">Loading appointments...</p>
          ) : appointments.length === 0 ? (
            <p className="text-center py-8 text-gray-500">No appointments</p>
          ) : (
            <div className="space-y-3">
              {appointments.map(apt => (
                <div key={apt.id} className="flex items-center justify-between p-4 border rounded-lg hover:bg-gray-50">
                  <div>
                    <h3 className="font-semibold text-gray-900">{apt.title}</h3>
                    <p className="text-sm text-gray-500">
                      {new Date(apt.start_time).toLocaleString()}
                    </p>
                  </div>
                  <div className="flex items-center gap-2">
                    <span className={`px-2 py-1 rounded text-xs font-medium ${
                      apt.status === 'completed' ? 'bg-green-100 text-green-800' :
                      apt.status === 'scheduled' ? 'bg-blue-100 text-blue-800' :
                      'bg-gray-100 text-gray-800'
                    }`}>
                      {apt.status}
                    </span>
                    {canWrite(role) && <Button variant="outline" size="sm">Edit</Button>}
                  </div>
                </div>
              ))}
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
