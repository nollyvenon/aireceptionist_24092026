'use client'

import { useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import api from '@/lib/api'

interface Appointment {
  id: string
  title: string
  contact_id: string
  start_time: string
  end_time: string
  status: string
}

export default function AppointmentsPage() {
  const [appointments, setAppointments] = useState<Appointment[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchAppointments = async () => {
      try {
        const response = await api.get('/v1/appointments?page=1&page_size=50')
        setAppointments(response.data.items || [])
      } catch (error) {
        console.error('Failed to fetch appointments:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchAppointments()
  }, [])

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Appointments</h1>
        <Button className="bg-blue-600 hover:bg-blue-700">+ New Appointment</Button>
      </div>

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
                    <Button variant="outline" size="sm">Edit</Button>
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
