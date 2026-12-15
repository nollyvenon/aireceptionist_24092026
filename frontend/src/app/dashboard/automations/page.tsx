'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { canDelete, canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Trigger = 'call_ended' | 'appointment_created' | 'lead_created' | 'contact_created'
type ActionType = 'send_sms' | 'create_task' | 'add_note_to_contact'

type Automation = {
  id: string
  name: string
  description: string | null
  trigger: Trigger
  action_type: ActionType
  action_params: Record<string, unknown>
  is_active: boolean
  executions: number
  last_executed: string | null
}

type AutomationRun = {
  id: string
  status: 'success' | 'failed'
  error: string | null
  entity_type: string
  started_at: string | null
}

const TRIGGER_LABELS: Record<Trigger, string> = {
  call_ended: 'Call ended',
  appointment_created: 'Appointment created',
  lead_created: 'Lead created',
  contact_created: 'Contact created',
}

const ACTION_LABELS: Record<ActionType, string> = {
  send_sms: 'Send a text message',
  create_task: 'Create a task',
  add_note_to_contact: 'Add a note to the contact',
}

const EMPTY_FORM = {
  name: '',
  description: '',
  trigger: 'call_ended' as Trigger,
  actionType: 'add_note_to_contact' as ActionType,
  body: '',
  title: '',
  dueInHours: '',
}

type FormState = typeof EMPTY_FORM

function paramsFor(form: FormState): Record<string, unknown> {
  if (form.actionType === 'create_task') {
    const params: Record<string, unknown> = { title: form.title.trim() }
    if (form.dueInHours.trim() !== '') params.due_in_hours = Number(form.dueInHours)
    return params
  }
  return { body: form.body.trim() }
}

function formFor(automation: Automation): FormState {
  const params = automation.action_params
  return {
    name: automation.name,
    description: automation.description ?? '',
    trigger: automation.trigger,
    actionType: automation.action_type,
    body: typeof params.body === 'string' ? params.body : '',
    title: typeof params.title === 'string' ? params.title : '',
    dueInHours: typeof params.due_in_hours === 'number' ? String(params.due_in_hours) : '',
  }
}

export default function AutomationsPage() {
  const { role } = useCurrentUser()
  const [automations, setAutomations] = useState<Automation[]>([])
  const [loading, setLoading] = useState(true)
  const [error, setError] = useState('')
  const [form, setForm] = useState<FormState>(EMPTY_FORM)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [formError, setFormError] = useState('')
  const [pendingDeleteId, setPendingDeleteId] = useState<string | null>(null)
  const [runsFor, setRunsFor] = useState<Automation | null>(null)
  const [runs, setRuns] = useState<AutomationRun[]>([])
  const [runsLoading, setRunsLoading] = useState(false)
  const [runsError, setRunsError] = useState('')

  const load = useCallback(async () => {
    const response = await api.get('/v1/automations', { params: { page_size: 100 } })
    setAutomations(response.data.items)
  }, [])

  useEffect(() => {
    load()
      .catch((err) => setError(errorDetail(err, 'Automations could not be loaded.')))
      .finally(() => setLoading(false))
  }, [load])

  const update = (patch: Partial<FormState>) => setForm((current) => ({ ...current, ...patch }))

  const resetForm = () => {
    setForm(EMPTY_FORM)
    setEditingId(null)
    setFormError('')
  }

  const save = async (event: FormEvent) => {
    event.preventDefault()
    setFormError('')
    const body = {
      name: form.name.trim(),
      description: form.description.trim() || null,
      trigger: form.trigger,
      action_type: form.actionType,
      action_params: paramsFor(form),
    }
    try {
      if (editingId) {
        await api.patch(`/v1/automations/${editingId}`, body)
      } else {
        await api.post('/v1/automations', body)
      }
      resetForm()
      await load()
    } catch (err) {
      setFormError(errorDetail(err, 'The automation could not be saved.'))
    }
  }

  const startEdit = (automation: Automation) => {
    setEditingId(automation.id)
    setForm(formFor(automation))
    setFormError('')
  }

  const toggle = async (automation: Automation) => {
    setError('')
    try {
      const path = automation.is_active ? 'disable' : 'enable'
      const response = await api.post(`/v1/automations/${automation.id}/${path}`)
      setAutomations((current) =>
        current.map((item) => (item.id === automation.id ? { ...item, is_active: response.data.is_active } : item))
      )
    } catch (err) {
      setError(errorDetail(err, 'The automation could not be switched.'))
    }
  }

  const remove = async (id: string) => {
    setError('')
    try {
      await api.delete(`/v1/automations/${id}`)
      setPendingDeleteId(null)
      if (runsFor?.id === id) setRunsFor(null)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The automation could not be deleted.'))
    }
  }

  const showRuns = async (automation: Automation) => {
    setRunsFor(automation)
    setRuns([])
    setRunsError('')
    setRunsLoading(true)
    try {
      const response = await api.get(`/v1/automations/${automation.id}/runs`, { params: { page_size: 20 } })
      setRuns(response.data.items)
    } catch (err) {
      setRunsError(errorDetail(err, 'The run history could not be loaded.'))
    } finally {
      setRunsLoading(false)
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-gray-900">Automations</h1>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}

      {canWrite(role) && (
      <Card className="bg-white">
        <CardHeader>
          <CardTitle>{editingId ? 'Edit automation' : 'New automation'}</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={save} className="grid gap-4 md:grid-cols-2">
            <div className="space-y-2">
              <Label htmlFor="automation-name">Name</Label>
              <Input id="automation-name" value={form.name} onChange={(e) => update({ name: e.target.value })} required maxLength={255} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="automation-description">Description</Label>
              <Input id="automation-description" value={form.description} onChange={(e) => update({ description: e.target.value })} maxLength={2000} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="automation-trigger">When</Label>
              <select
                id="automation-trigger"
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
                value={form.trigger}
                onChange={(e) => update({ trigger: e.target.value as Trigger })}
              >
                {(Object.keys(TRIGGER_LABELS) as Trigger[]).map((trigger) => (
                  <option key={trigger} value={trigger}>{TRIGGER_LABELS[trigger]}</option>
                ))}
              </select>
            </div>
            <div className="space-y-2">
              <Label htmlFor="automation-action">Do</Label>
              <select
                id="automation-action"
                className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
                value={form.actionType}
                onChange={(e) => update({ actionType: e.target.value as ActionType })}
              >
                {(Object.keys(ACTION_LABELS) as ActionType[]).map((action) => (
                  <option key={action} value={action}>{ACTION_LABELS[action]}</option>
                ))}
              </select>
            </div>

            {form.actionType === 'create_task' ? (
              <>
                <div className="space-y-2">
                  <Label htmlFor="automation-task-title">Task title</Label>
                  <Input id="automation-task-title" value={form.title} onChange={(e) => update({ title: e.target.value })} required maxLength={255} />
                </div>
                <div className="space-y-2">
                  <Label htmlFor="automation-due">Due in hours (optional)</Label>
                  <Input id="automation-due" type="number" min={0} max={8760} value={form.dueInHours} onChange={(e) => update({ dueInHours: e.target.value })} />
                </div>
              </>
            ) : (
              <div className="space-y-2 md:col-span-2">
                <Label htmlFor="automation-body">{form.actionType === 'send_sms' ? 'Text message' : 'Note'}</Label>
                <textarea
                  id="automation-body"
                  className="w-full rounded-md border border-gray-300 px-3 py-2 text-sm"
                  rows={3}
                  value={form.body}
                  onChange={(e) => update({ body: e.target.value })}
                  required
                  maxLength={form.actionType === 'send_sms' ? 1000 : 5000}
                />
              </div>
            )}

            <div className="flex items-end gap-3 md:col-span-2">
              <Button type="submit">{editingId ? 'Save changes' : 'Create automation'}</Button>
              {editingId && (
                <Button type="button" variant="outline" onClick={resetForm}>Cancel</Button>
              )}
            </div>
          </form>
          {formError && <p role="alert" className="mt-3 text-sm text-red-600">{formError}</p>}
        </CardContent>
      </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Your automations</CardTitle>
        </CardHeader>
        <CardContent>
          {loading && <p className="text-sm text-gray-500">Loading automations...</p>}
          {!loading && !error && automations.length === 0 && (
            <p className="text-sm text-gray-500">No automations yet. Create one above to start.</p>
          )}
          {automations.length > 0 && (
            <ul className="divide-y divide-gray-200">
              {automations.map((automation) => (
                <li key={automation.id} className="flex flex-wrap items-center justify-between gap-3 py-3">
                  <div>
                    <p className="font-medium text-gray-900">{automation.name}</p>
                    <p className="text-sm text-gray-600">
                      {TRIGGER_LABELS[automation.trigger]} then {ACTION_LABELS[automation.action_type]}
                    </p>
                    <p className="text-xs text-gray-500">Ran {automation.executions} times</p>
                  </div>
                  <div className="flex flex-wrap items-center gap-2">
                    {canWrite(role) && (
                    <Button
                      type="button"
                      variant="outline"
                      size="sm"
                      role="switch"
                      aria-checked={automation.is_active}
                      aria-label={`${automation.is_active ? 'Disable' : 'Enable'} ${automation.name}`}
                      onClick={() => toggle(automation)}
                    >
                      {automation.is_active ? 'Enabled' : 'Disabled'}
                    </Button>
                    )}
                    {canWrite(role) && (
                      <Button type="button" variant="ghost" size="sm" onClick={() => startEdit(automation)}>
                        Edit {automation.name}
                      </Button>
                    )}
                    <Button type="button" variant="ghost" size="sm" onClick={() => showRuns(automation)}>
                      Run history for {automation.name}
                    </Button>
                    {!canDelete(role) ? null : pendingDeleteId === automation.id ? (
                      <span className="flex items-center gap-2 text-sm">
                        <span>Delete this automation?</span>
                        <Button type="button" size="sm" onClick={() => remove(automation.id)}>Confirm delete</Button>
                        <Button type="button" size="sm" variant="outline" onClick={() => setPendingDeleteId(null)}>Keep it</Button>
                      </span>
                    ) : (
                      <Button type="button" variant="ghost" size="sm" onClick={() => setPendingDeleteId(automation.id)}>
                        Delete {automation.name}
                      </Button>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {runsFor && (
        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Run history: {runsFor.name}</CardTitle>
          </CardHeader>
          <CardContent>
            {runsLoading && <p className="text-sm text-gray-500">Loading run history...</p>}
            {runsError && <p role="alert" className="text-sm text-red-600">{runsError}</p>}
            {!runsLoading && !runsError && runs.length === 0 && (
              <p className="text-sm text-gray-500">This automation has not run yet.</p>
            )}
            {runs.length > 0 && (
              <ul className="divide-y divide-gray-200">
                {runs.map((run) => (
                  <li key={run.id} className="py-2 text-sm">
                    <span className={run.status === 'success' ? 'font-medium text-green-700' : 'font-medium text-red-700'}>
                      {run.status === 'success' ? 'Succeeded' : 'Failed'}
                    </span>{' '}
                    <span className="text-gray-600">{run.entity_type}</span>{' '}
                    <span className="text-gray-500">{run.started_at ? new Date(run.started_at).toLocaleString() : ''}</span>
                    {run.error && <p className="text-red-600">{run.error}</p>}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      )}
    </div>
  )
}
