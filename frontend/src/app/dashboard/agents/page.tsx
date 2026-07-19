'use client'

import { useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import api from '@/lib/api'

interface Agent {
  id: string
  name: string
  description?: string
  voice_id: string
  is_active: boolean
  is_trained: boolean
}

export default function AgentsPage() {
  const [agents, setAgents] = useState<Agent[]>([])
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    const fetchAgents = async () => {
      try {
        const response = await api.get('/v1/agents?page=1&page_size=50')
        setAgents(response.data.items || [])
      } catch (error) {
        console.error('Failed to fetch agents:', error)
      } finally {
        setLoading(false)
      }
    }

    fetchAgents()
  }, [])

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">AI Agents</h1>
        <Button className="bg-blue-600 hover:bg-blue-700">+ Create Agent</Button>
      </div>

      {loading ? (
        <p className="text-center py-8 text-gray-500">Loading agents...</p>
      ) : agents.length === 0 ? (
        <Card className="bg-white">
          <CardContent className="py-12">
            <p className="text-center text-gray-500">No AI agents created yet</p>
            <p className="text-center text-gray-400 text-sm mt-2">Create your first AI receptionist to get started</p>
          </CardContent>
        </Card>
      ) : (
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          {agents.map(agent => (
            <Card key={agent.id} className="bg-white">
              <CardHeader>
                <CardTitle className="text-lg">{agent.name}</CardTitle>
              </CardHeader>
              <CardContent>
                <p className="text-sm text-gray-600 mb-4">{agent.description || 'No description'}</p>
                <div className="flex gap-2 mb-4">
                  <span className={`px-2 py-1 rounded text-xs font-medium ${
                    agent.is_active ? 'bg-green-100 text-green-800' : 'bg-gray-100 text-gray-800'
                  }`}>
                    {agent.is_active ? 'Active' : 'Inactive'}
                  </span>
                  <span className={`px-2 py-1 rounded text-xs font-medium ${
                    agent.is_trained ? 'bg-blue-100 text-blue-800' : 'bg-yellow-100 text-yellow-800'
                  }`}>
                    {agent.is_trained ? 'Trained' : 'Training'}
                  </span>
                </div>
                <Button className="w-full bg-blue-600 hover:bg-blue-700">Edit</Button>
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
