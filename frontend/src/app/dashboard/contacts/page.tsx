'use client'

import { FormEvent, useEffect, useState } from 'react'
import Link from 'next/link'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'
import { canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface Contact {
  id: string
  first_name: string
  last_name: string
  email: string
  phone: string
  lead_status: string
  created_at: string
}

const EMPTY_FORM = { first_name: '', last_name: '', email: '', phone: '', job_title: '' }

export default function ContactsPage() {
  const { role } = useCurrentUser()
  const [contacts, setContacts] = useState<Contact[]>([])
  const [loading, setLoading] = useState(true)
  const [form, setForm] = useState(EMPTY_FORM)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = async () => {
    const response = await api.get('/v1/contacts?page=1&page_size=50')
    setContacts(response.data.items || [])
  }

  useEffect(() => {
    load()
      .catch((err) => {
        console.error('Failed to fetch contacts:', err)
      })
      .finally(() => setLoading(false))
    // load() only reads the API; it is stable for the lifetime of the page.
    // eslint-disable-next-line react-hooks/exhaustive-deps
  }, [])

  const update = (field: keyof typeof EMPTY_FORM) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [field]: e.target.value })

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      const body = Object.fromEntries(Object.entries(form).filter(([, value]) => value.trim() !== ''))
      await api.post('/v1/contacts', body)
      setForm(EMPTY_FORM)
      setMessage('Contact saved.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The contact could not be saved.'))
    }
  }

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Contacts</h1>
        {canWrite(role) && (
          <Button
            className="bg-blue-600 hover:bg-blue-700"
            onClick={() => document.getElementById('contact-first-name')?.focus()}
          >
            + Add Contact
          </Button>
        )}
      </div>

      {canWrite(role) && (
        <Card className="bg-white mb-8">
          <CardHeader>
            <CardTitle>Add a contact</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="grid gap-3 md:grid-cols-3">
              <div className="space-y-2">
                <Label htmlFor="contact-first-name">First name</Label>
                <Input id="contact-first-name" value={form.first_name} onChange={update('first_name')} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="contact-last-name">Last name</Label>
                <Input id="contact-last-name" value={form.last_name} onChange={update('last_name')} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="contact-email">Email</Label>
                <Input id="contact-email" type="email" value={form.email} onChange={update('email')} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="contact-phone">Phone</Label>
                <Input id="contact-phone" value={form.phone} onChange={update('phone')} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="contact-job-title">Job title</Label>
                <Input id="contact-job-title" value={form.job_title} onChange={update('job_title')} />
              </div>
              <div className="flex items-end">
                <Button type="submit">Save contact</Button>
              </div>
            </form>
            {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
            {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>All Contacts</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-center py-8 text-gray-500">Loading contacts...</p>
          ) : contacts.length === 0 ? (
            <p className="text-center py-8 text-gray-500">No contacts yet</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b">
                  <tr className="text-left">
                    <th className="pb-3 font-semibold text-gray-700">Name</th>
                    <th className="pb-3 font-semibold text-gray-700">Email</th>
                    <th className="pb-3 font-semibold text-gray-700">Phone</th>
                    <th className="pb-3 font-semibold text-gray-700">Lead Status</th>
                    <th className="pb-3 font-semibold text-gray-700">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {contacts.map(contact => (
                    <tr key={contact.id} className="border-b hover:bg-gray-50">
                      <td className="py-3">{contact.first_name} {contact.last_name}</td>
                      <td className="py-3">{contact.email}</td>
                      <td className="py-3">{contact.phone}</td>
                      <td className="py-3">
                        <span className={`px-2 py-1 rounded text-xs font-medium ${
                          contact.lead_status === 'qualified' ? 'bg-green-100 text-green-800' :
                          contact.lead_status === 'new' ? 'bg-blue-100 text-blue-800' :
                          'bg-gray-100 text-gray-800'
                        }`}>
                          {contact.lead_status || 'unqualified'}
                        </span>
                      </td>
                      <td className="py-3">
                        <Link href={`/dashboard/contacts/${contact.id}`} className="inline-flex items-center rounded-md border px-3 py-1 text-sm hover:bg-gray-50">View</Link>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
