'use client'

import { useEffect, useState } from 'react'
import Link from 'next/link'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import api from '@/lib/api'

interface Contact {
  id: string
  first_name: string
  last_name: string
  email: string
  phone: string
  lead_status: string
  created_at: string
}

export default function ContactsPage() {
  const [contacts, setContacts] = useState<Contact[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchContacts = async () => {
      try {
        const response = await api.get('/v1/contacts?page=1&page_size=50')
        setContacts(response.data.items || [])
      } catch (error) {
        console.error('Failed to fetch contacts:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchContacts()
  }, [])

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Contacts</h1>
        <Button className="bg-blue-600 hover:bg-blue-700">+ Add Contact</Button>
      </div>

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
