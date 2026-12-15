'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Task = { id: string; title: string; due_at: string | null; status: string }

export default function TasksPage() {
  const { role } = useCurrentUser()
  const [tasks, setTasks] = useState<Task[]>([])
  const [title, setTitle] = useState('')
  const [dueAt, setDueAt] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const response = await api.get('/v1/tasks', { params: { status: 'open', page_size: 100 } })
    setTasks(response.data.items)
  }, [])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'Tasks could not be loaded.')))
  }, [load])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    try {
      const body: Record<string, string> = { title }
      if (dueAt) body.due_at = new Date(dueAt).toISOString()
      await api.post('/v1/tasks', body)
      setTitle('')
      setDueAt('')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The task could not be saved.'))
    }
  }

  const complete = async (id: string) => {
    setError('')
    try {
      await api.post(`/v1/tasks/${id}/complete`)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The task could not be completed.'))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-gray-900">Tasks</h1>

      {canWrite(role) && (
        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Add a task</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="flex flex-wrap items-end gap-3">
              <div className="space-y-2">
                <Label htmlFor="task-title">Task</Label>
                <Input id="task-title" value={title} onChange={(e) => setTitle(e.target.value)} required />
              </div>
              <div className="space-y-2">
                <Label htmlFor="task-due">Due</Label>
                <Input id="task-due" type="datetime-local" value={dueAt} onChange={(e) => setDueAt(e.target.value)} />
              </div>
              <Button type="submit">Add task</Button>
            </form>
            {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Open tasks</CardTitle>
        </CardHeader>
        <CardContent>
          {tasks.length === 0 ? (
            <p className="py-8 text-center text-gray-500">No open tasks</p>
          ) : (
            <ul className="divide-y">
              {tasks.map((task) => (
                <li key={task.id} className="flex items-center justify-between py-3">
                  <div>
                    <p className="font-medium text-gray-900">{task.title}</p>
                    <p className="text-sm text-gray-500">
                      {task.due_at ? `Due ${new Date(task.due_at).toLocaleString()}` : 'No due date'}
                    </p>
                  </div>
                  {canWrite(role) && (
                    <Button type="button" variant="outline" onClick={() => complete(task.id)}>
                      Complete
                    </Button>
                  )}
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
