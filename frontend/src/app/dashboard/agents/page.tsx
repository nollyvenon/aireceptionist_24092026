'use client'

import { FormEvent, useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'
import { canConfigure, canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface Agent {
  id: string
  name: string
  description?: string
  voice_id: string
  is_active: boolean
  is_trained: boolean
}

const EMPTY_FORM = { name: '', description: '', greeting: '' }

export default function AgentsPage() {
  const { role } = useCurrentUser()
  const [agents, setAgents] = useState<Agent[]>([])
  const [loading, setLoading] = useState(true)
  const [form, setForm] = useState(EMPTY_FORM)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = async () => {
    const response = await api.get('/v1/agents?page=1&page_size=50')
    setAgents(response.data.items || [])
  }

  useEffect(() => {
    load()
      .catch((err) => {
        console.error('Failed to fetch agents:', err)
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
      const body = Object.fromEntries(Object.entries(form).filter(([, value]) => value.trim() !== ''))
      await api.post('/v1/agents', body)
      setForm(EMPTY_FORM)
      setMessage('Agent created.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The agent could not be created.'))
    }
  }

  const update = (field: keyof typeof EMPTY_FORM) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [field]: e.target.value })

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">AI Agents</h1>
        {canWrite(role) && (
          <Button
            className="bg-blue-600 hover:bg-blue-700"
            onClick={() => document.getElementById('agent-name')?.focus()}
          >
            + Create Agent
          </Button>
        )}
      </div>

      {canWrite(role) && (
        <Card className="bg-white mb-8">
          <CardHeader>
            <CardTitle>Create an agent</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="grid gap-3 md:grid-cols-3">
              <div className="space-y-2">
                <Label htmlFor="agent-name">Name</Label>
                <Input id="agent-name" value={form.name} onChange={update('name')} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="agent-description">Description</Label>
                <Input id="agent-description" value={form.description} onChange={update('description')} />
              </div>
              <div className="space-y-2">
                <Label htmlFor="agent-greeting">Greeting</Label>
                <Input id="agent-greeting" value={form.greeting} onChange={update('greeting')} />
              </div>
              <div className="flex items-end">
                <Button type="submit">Save agent</Button>
              </div>
            </form>
            {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
            {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      )}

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
                {canConfigure(role) && <Button className="w-full bg-blue-600 hover:bg-blue-700">Edit</Button>}
              </CardContent>
            </Card>
          ))}
        </div>
      )}
    </div>
  )
}
