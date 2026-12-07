'use client'

import { useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import api from '@/lib/api'
import { CallSummaryPanel } from '@/components/copilot/call-summary-panel'
import { isFeatureEnabled } from '@/lib/features'

interface Call {
  id: string
  from_number: string
  to_number: string
  status: string
  duration_seconds: number
  transcript?: string
  summary?: string
  started_at: string
}

export default function CallsPage() {
  const [calls, setCalls] = useState<Call[]>([])
  const [loading, setLoading] = useState(true)
  const [selectedCallId, setSelectedCallId] = useState<string | null>(null)
  const copilotEnabled = isFeatureEnabled('copilot')

  useEffect(() => {
    const fetchCalls = async () => {
      try {
        const response = await api.get('/v1/calls?page=1&page_size=20')
        setCalls(response.data.items || [])
      } catch (error) {
        console.error('Failed to fetch calls:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchCalls()
  }, [])

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Call History</h1>
      </div>

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Recent Calls</CardTitle>
        </CardHeader>
        <CardContent>
          {loading ? (
            <p className="text-center py-8 text-gray-500">Loading calls...</p>
          ) : calls.length === 0 ? (
            <p className="text-center py-8 text-gray-500">No calls yet</p>
          ) : (
            <div className="overflow-x-auto">
              <table className="w-full text-sm">
                <thead className="border-b">
                  <tr className="text-left">
                    <th className="pb-3 font-semibold text-gray-700">From</th>
                    <th className="pb-3 font-semibold text-gray-700">To</th>
                    <th className="pb-3 font-semibold text-gray-700">Duration</th>
                    <th className="pb-3 font-semibold text-gray-700">Status</th>
                    <th className="pb-3 font-semibold text-gray-700">Date</th>
                    <th className="pb-3 font-semibold text-gray-700">Actions</th>
                  </tr>
                </thead>
                <tbody>
                  {calls.map(call => (
                    <tr key={call.id} className="border-b hover:bg-gray-50">
                      <td className="py-3">{call.from_number}</td>
                      <td className="py-3">{call.to_number}</td>
                      <td className="py-3">{call.duration_seconds}s</td>
                      <td className="py-3">
                        <span className={`px-2 py-1 rounded text-xs font-medium ${
                          call.status === 'completed' ? 'bg-green-100 text-green-800' :
                          call.status === 'missed' ? 'bg-red-100 text-red-800' :
                          'bg-blue-100 text-blue-800'
                        }`}>
                          {call.status}
                        </span>
                      </td>
                      <td className="py-3">{new Date(call.started_at).toLocaleString()}</td>
                      <td className="py-3">
                        <Button variant="outline" size="sm" onClick={() => setSelectedCallId(call.id)}>
                          View
                        </Button>
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          )}
        </CardContent>
      </Card>

      {copilotEnabled && selectedCallId && (
        <div className="mt-6">
          <CallSummaryPanel key={selectedCallId} callId={selectedCallId} />
        </div>
      )}
    </div>
  )
}
