'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api from '@/lib/api'
import {
  ActionDraft,
  AutomationCatalog,
  AutomationRule,
  AutomationRun,
  AutomationRunDetail,
  CatalogTrigger,
  ConditionDraft,
  NoticeList,
  OWNER_RECIPIENT,
  RuleDraft,
  buildRuleBody,
  createRule,
  deleteRule,
  draftFromRule,
  emptyDraft,
  fetchCatalog,
  fetchNotifications,
  fetchRunDetail,
  fetchRuns,
  fetchRules,
  markNotificationRead,
  newAction,
  retryRun,
  triggerSpec,
  updateRule,
} from '@/lib/automations'
import { CONFIG_ROLES, describeError, fetchRole } from '@/lib/providers'

interface StaffMember {
  id: string
  first_name: string
  last_name: string
  email: string
  is_active: boolean
}

const RUN_STATUSES = ['queued', 'running', 'retrying', 'succeeded', 'failed', 'skipped']
const FREQUENCY_LABELS: Record<string, string> = { hourly: 'Every hour', daily: 'Every day at a set time' }
const ACTION_TYPES = ['send_sms', 'send_email', 'create_task', 'update_field', 'notify_user'] as const

// The API stores times as naive UTC. Without a zone marker the browser would read them as local time.
function parseUtc(value: string): Date {
  return new Date(/([zZ]|[+-]\d{2}:?\d{2})$/.test(value) ? value : `${value}Z`)
}

function formatTime(value: string | null): string {
  return value ? parseUtc(value).toLocaleString() : '—'
}

function staffName(member: StaffMember): string {
  return `${member.first_name} ${member.last_name}`.trim() || member.email
}

/** Drops the actions a new trigger cannot use, and clears owner assignment when the trigger has no owner. */
function fitActions(actions: ActionDraft[], spec: CatalogTrigger | undefined): ActionDraft[] {
  return actions
    .filter((action) => !(action.type === 'notify_user' && action.recipient === OWNER_RECIPIENT && !spec?.has_owner))
    .filter((action) => !(action.type === 'update_field' && action.target === 'lead' && spec?.subject !== 'lead'))
    .map((action) => (action.type === 'create_task' && !spec?.has_owner ? { ...action, assignToOwner: false } : action))
}

function ConditionRow({
  index,
  condition,
  catalog,
  trigger,
  onChange,
  onRemove,
}: {
  index: number
  condition: ConditionDraft
  catalog: AutomationCatalog
  trigger: CatalogTrigger | undefined
  onChange: (next: ConditionDraft) => void
  onRemove: () => void
}) {
  const fields = trigger?.condition_fields ?? []
  const field = fields.find((item) => item.field === condition.field)
  const operators = field?.operators ?? catalog.operators
  const valueless = catalog.valueless_operators.includes(condition.operator)
  return (
    <div className="grid gap-2 rounded border p-2">
      <div>
        <Label htmlFor={`automation-condition-field-${index}`}>Condition {index + 1} field</Label>
        <select
          id={`automation-condition-field-${index}`}
          className="w-full rounded border p-2 text-sm"
          value={condition.field}
          onChange={(e) => {
            const next = fields.find((item) => item.field === e.target.value)
            onChange({ field: e.target.value, operator: next?.operators[0] ?? '', value: '' })
          }}
        >
          <option value="">Choose a field</option>
          {fields.map((item) => (
            <option key={item.field} value={item.field}>{item.field}</option>
          ))}
        </select>
      </div>
      <div>
        <Label htmlFor={`automation-condition-operator-${index}`}>Condition {index + 1} operator</Label>
        <select
          id={`automation-condition-operator-${index}`}
          className="w-full rounded border p-2 text-sm"
          value={condition.operator}
          onChange={(e) => onChange({ ...condition, operator: e.target.value })}
        >
          <option value="">Choose an operator</option>
          {operators.map((operator) => (
            <option key={operator} value={operator}>{operator}</option>
          ))}
        </select>
      </div>
      {!valueless && (
        <div>
          <Label htmlFor={`automation-condition-value-${index}`}>Condition {index + 1} value</Label>
          <Input
            id={`automation-condition-value-${index}`}
            type={field?.kind === 'number' ? 'number' : 'text'}
            value={condition.value}
            onChange={(e) => onChange({ ...condition, value: e.target.value })}
          />
        </div>
      )}
      <Button type="button" variant="outline" onClick={onRemove}>Remove condition {index + 1}</Button>
    </div>
  )
}

function ActionRow({
  index,
  action,
  catalog,
  trigger,
  staff,
  onChange,
  onRemove,
}: {
  index: number
  action: ActionDraft
  catalog: AutomationCatalog
  trigger: CatalogTrigger | undefined
  staff: StaffMember[]
  onChange: (next: ActionDraft) => void
  onRemove: () => void
}) {
  const id = (name: string) => `automation-action-${name}-${index}`
  const typeLabel = (key: string) => catalog.actions.find((item) => item.key === key)?.label ?? key
  return (
    <div className="grid gap-2 rounded border p-2">
      <div>
        <Label htmlFor={id('type')}>Action {index + 1}</Label>
        <select
          id={id('type')}
          className="w-full rounded border p-2 text-sm"
          value={action.type}
          onChange={(e) => onChange(newAction(e.target.value as ActionDraft['type']))}
        >
          {ACTION_TYPES.map((type) => (
            <option key={type} value={type}>{typeLabel(type)}</option>
          ))}
        </select>
      </div>

      {action.type === 'send_sms' && (
        <div>
          <Label htmlFor={id('body')}>Text message</Label>
          <textarea id={id('body')} className="w-full rounded border p-2 text-sm" rows={3} value={action.body} onChange={(e) => onChange({ ...action, body: e.target.value })} />
        </div>
      )}

      {action.type === 'send_email' && (
        <>
          <div>
            <Label htmlFor={id('subject')}>Email subject</Label>
            <Input id={id('subject')} value={action.subject} onChange={(e) => onChange({ ...action, subject: e.target.value })} />
          </div>
          <div>
            <Label htmlFor={id('body')}>Email body</Label>
            <textarea id={id('body')} className="w-full rounded border p-2 text-sm" rows={3} value={action.body} onChange={(e) => onChange({ ...action, body: e.target.value })} />
          </div>
        </>
      )}

      {action.type === 'create_task' && (
        <>
          <div>
            <Label htmlFor={id('title')}>Task title</Label>
            <Input id={id('title')} value={action.title} onChange={(e) => onChange({ ...action, title: e.target.value })} />
          </div>
          <div>
            <Label htmlFor={id('due')}>Due in hours (optional)</Label>
            <Input id={id('due')} type="number" min={0} value={action.dueInHours} onChange={(e) => onChange({ ...action, dueInHours: e.target.value })} />
          </div>
          {trigger?.has_owner && (
            <label className="flex items-center gap-2 text-sm">
              <input type="checkbox" checked={action.assignToOwner} onChange={(e) => onChange({ ...action, assignToOwner: e.target.checked })} />
              Assign to the owner of the record
            </label>
          )}
        </>
      )}

      {action.type === 'update_field' && (
        <UpdateFieldFields index={index} action={action} catalog={catalog} trigger={trigger} onChange={onChange} />
      )}

      {action.type === 'notify_user' && (
        <>
          <div>
            <Label htmlFor={id('recipient')}>Notify</Label>
            <select id={id('recipient')} className="w-full rounded border p-2 text-sm" value={action.recipient} onChange={(e) => onChange({ ...action, recipient: e.target.value })}>
              {trigger?.has_owner && <option value={OWNER_RECIPIENT}>The owner of the record</option>}
              {staff.filter((member) => member.is_active).map((member) => (
                <option key={member.id} value={member.id}>{staffName(member)}</option>
              ))}
            </select>
          </div>
          <div>
            <Label htmlFor={id('title')}>Notification title</Label>
            <Input id={id('title')} value={action.title} onChange={(e) => onChange({ ...action, title: e.target.value })} />
          </div>
          <div>
            <Label htmlFor={id('body')}>Notification text</Label>
            <textarea id={id('body')} className="w-full rounded border p-2 text-sm" rows={2} value={action.body} onChange={(e) => onChange({ ...action, body: e.target.value })} />
          </div>
        </>
      )}

      {trigger && (
        <p className="text-xs text-gray-500">Merge fields: {trigger.merge_fields.map((name) => `{{${name}}}`).join(', ')}</p>
      )}
      <Button type="button" variant="outline" onClick={onRemove}>Remove action {index + 1}</Button>
    </div>
  )
}

function UpdateFieldFields({
  index,
  action,
  catalog,
  trigger,
  onChange,
}: {
  index: number
  action: Extract<ActionDraft, { type: 'update_field' }>
  catalog: AutomationCatalog
  trigger: CatalogTrigger | undefined
  onChange: (next: ActionDraft) => void
}) {
  const targets = trigger?.subject === 'lead' ? ['contact', 'lead'] : ['contact']
  const fields = Object.keys(catalog.update_fields[action.target] ?? {})
  const values = catalog.update_fields[action.target]?.[action.field] ?? []
  return (
    <>
      <div>
        <Label htmlFor={`automation-action-target-${index}`}>Record to update</Label>
        <select
          id={`automation-action-target-${index}`}
          className="w-full rounded border p-2 text-sm"
          value={action.target}
          onChange={(e) => {
            const target = e.target.value === 'lead' ? 'lead' : 'contact'
            const field = Object.keys(catalog.update_fields[target] ?? {})[0] ?? ''
            onChange({ ...action, target, field, value: catalog.update_fields[target]?.[field]?.[0] ?? '' })
          }}
        >
          {targets.map((target) => (
            <option key={target} value={target}>{target}</option>
          ))}
        </select>
      </div>
      <div>
        <Label htmlFor={`automation-action-field-${index}`}>Field to set</Label>
        <select
          id={`automation-action-field-${index}`}
          className="w-full rounded border p-2 text-sm"
          value={action.field}
          onChange={(e) => onChange({ ...action, field: e.target.value, value: catalog.update_fields[action.target]?.[e.target.value]?.[0] ?? '' })}
        >
          {fields.map((field) => (
            <option key={field} value={field}>{field}</option>
          ))}
        </select>
      </div>
      <div>
        <Label htmlFor={`automation-action-value-${index}`}>New value</Label>
        <select id={`automation-action-value-${index}`} className="w-full rounded border p-2 text-sm" value={action.value} onChange={(e) => onChange({ ...action, value: e.target.value })}>
          {values.map((value) => (
            <option key={value} value={value}>{value}</option>
          ))}
        </select>
      </div>
    </>
  )
}

export default function AutomationsPage() {
  const [catalog, setCatalog] = useState<AutomationCatalog | null>(null)
  const [rules, setRules] = useState<AutomationRule[]>([])
  const [runs, setRuns] = useState<AutomationRun[]>([])
  const [runStatus, setRunStatus] = useState('')
  const [details, setDetails] = useState<Record<string, AutomationRunDetail>>({})
  const [notices, setNotices] = useState<NoticeList>({ unread: 0, items: [] })
  const [staff, setStaff] = useState<StaffMember[]>([])
  const [role, setRole] = useState('')
  const [draft, setDraft] = useState<RuleDraft | null>(null)
  const [editingId, setEditingId] = useState<string | null>(null)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const canChange = (CONFIG_ROLES as readonly string[]).includes(role)

  const reloadRules = useCallback(async () => {
    setRules((await fetchRules()).items)
  }, [])

  const reloadRuns = useCallback(async (status: string) => {
    setRuns((await fetchRuns({ status: status || undefined })).items)
  }, [])

  const reloadNotices = useCallback(async () => {
    setNotices(await fetchNotifications())
  }, [])

  useEffect(() => {
    Promise.all([
      fetchCatalog(),
      fetchRules(),
      fetchNotifications(),
      fetchRole(),
      api.get<StaffMember[]>('/v1/users').catch(() => ({ data: [] as StaffMember[] })),
    ])
      .then(([loadedCatalog, rulePage, notice, userRole, staffResponse]) => {
        setCatalog(loadedCatalog)
        setDraft(emptyDraft(loadedCatalog))
        setRules(rulePage.items)
        setNotices(notice)
        setRole(userRole)
        setStaff(staffResponse.data)
      })
      .catch((err) => setError(describeError(err, 'Automations could not be loaded.')))
  }, [])

  useEffect(() => {
    reloadRuns(runStatus).catch((err) => setError(describeError(err, 'The run history could not be loaded.')))
  }, [runStatus, reloadRuns])

  const updateDraft = (patch: Partial<RuleDraft>) => setDraft((current) => (current ? { ...current, ...patch } : current))

  const resetBuilder = (nextCatalog: AutomationCatalog) => {
    setEditingId(null)
    setDraft(emptyDraft(nextCatalog))
  }

  const save = async (event: FormEvent) => {
    event.preventDefault()
    if (!catalog || !draft) return
    setError('')
    setMessage('')
    try {
      const body = buildRuleBody(draft, catalog)
      if (editingId) {
        await updateRule(editingId, body)
        setMessage('Rule saved.')
      } else {
        await createRule(body)
        setMessage('Rule created.')
      }
      resetBuilder(catalog)
      await reloadRules()
    } catch (err) {
      setError(describeError(err, 'The rule could not be saved.'))
    }
  }

  const edit = (rule: AutomationRule) => {
    setEditingId(rule.id)
    setDraft(draftFromRule(rule))
    setError('')
    setMessage('')
  }

  const toggleActive = async (rule: AutomationRule) => {
    setError('')
    setMessage('')
    try {
      await updateRule(rule.id, { is_active: !rule.is_active })
      setMessage(rule.is_active ? 'Rule paused.' : 'Rule turned on.')
      await reloadRules()
    } catch (err) {
      setError(describeError(err, 'The rule could not be changed.'))
    }
  }

  const remove = async (rule: AutomationRule) => {
    if (!window.confirm(`Delete "${rule.name}"? Its run history stays in the log.`)) return
    setError('')
    setMessage('')
    try {
      await deleteRule(rule.id)
      if (editingId === rule.id && catalog) resetBuilder(catalog)
      setMessage('Rule deleted.')
      await reloadRules()
    } catch (err) {
      setError(describeError(err, 'The rule could not be deleted.'))
    }
  }

  const toggleDetails = async (run: AutomationRun) => {
    setError('')
    if (details[run.id]) {
      setDetails((current) => {
        const next = { ...current }
        delete next[run.id]
        return next
      })
      return
    }
    try {
      const detail = await fetchRunDetail(run.id)
      setDetails((current) => ({ ...current, [run.id]: detail }))
    } catch (err) {
      setError(describeError(err, 'The run could not be opened.'))
    }
  }

  const retry = async (run: AutomationRun) => {
    setError('')
    setMessage('')
    try {
      const detail = await retryRun(run.id)
      setDetails((current) => ({ ...current, [run.id]: detail }))
      setMessage('The run is queued again. Steps that already worked are not repeated.')
      await reloadRuns(runStatus)
    } catch (err) {
      setError(describeError(err, 'The run could not be retried.'))
    }
  }

  const read = async (id: string) => {
    setError('')
    try {
      await markNotificationRead(id)
      await reloadNotices()
    } catch (err) {
      setError(describeError(err, 'The notification could not be marked as read.'))
    }
  }

  if (!catalog || !draft) {
    return (
      <div className="space-y-4">
        {error ? <p role="alert" className="text-sm text-red-600">{error}</p> : <p className="text-sm text-gray-500">Loading automations…</p>}
      </div>
    )
  }

  const trigger = triggerSpec(catalog, draft.trigger)
  const canAddCondition = draft.conditions.length < catalog.max_conditions
  const canAddAction = draft.actions.length < catalog.max_actions

  return (
    <div className="grid gap-6 lg:grid-cols-[420px_1fr]">
      <div className="space-y-6">
        {canChange ? (
          <Card>
            <CardHeader>
              <CardTitle>{editingId ? 'Edit rule' : 'New rule'}</CardTitle>
            </CardHeader>
            <CardContent>
              <form onSubmit={save} className="space-y-3">
                <div>
                  <Label htmlFor="automation-name">Name</Label>
                  <Input id="automation-name" value={draft.name} onChange={(e) => updateDraft({ name: e.target.value })} required />
                </div>
                <div>
                  <Label htmlFor="automation-description">Description (optional)</Label>
                  <Input id="automation-description" value={draft.description} onChange={(e) => updateDraft({ description: e.target.value })} />
                </div>
                <div>
                  <Label htmlFor="automation-trigger">When</Label>
                  <select
                    id="automation-trigger"
                    className="w-full rounded border p-2 text-sm"
                    value={draft.trigger}
                    onChange={(e) => {
                      const fitted = fitActions(draft.actions, triggerSpec(catalog, e.target.value))
                      updateDraft({ trigger: e.target.value, conditions: [], actions: fitted })
                      setMessage(fitted.length < draft.actions.length ? 'Some actions were removed because they do not apply to the new trigger.' : '')
                    }}
                  >
                    {catalog.triggers.map((item) => (
                      <option key={item.key} value={item.key}>{item.label}</option>
                    ))}
                  </select>
                </div>

                {trigger?.schedule && (
                  <fieldset className="space-y-2 rounded border p-3">
                    <legend className="px-1 text-sm font-medium">Schedule</legend>
                    <div>
                      <Label htmlFor="automation-frequency">How often</Label>
                      <select id="automation-frequency" className="w-full rounded border p-2 text-sm" value={draft.frequency} onChange={(e) => updateDraft({ frequency: e.target.value === 'hourly' ? 'hourly' : 'daily' })}>
                        {catalog.schedule_frequencies.map((frequency) => (
                          <option key={frequency} value={frequency}>{FREQUENCY_LABELS[frequency] ?? frequency}</option>
                        ))}
                      </select>
                    </div>
                    {draft.frequency === 'daily' && (
                      <div>
                        <Label htmlFor="automation-time">Time (workspace time zone)</Label>
                        <Input id="automation-time" type="time" value={draft.time} onChange={(e) => updateDraft({ time: e.target.value })} />
                      </div>
                    )}
                    <div>
                      <Label htmlFor="automation-segment-tag">Contacts with tag (optional)</Label>
                      <Input id="automation-segment-tag" value={draft.segmentTag} onChange={(e) => updateDraft({ segmentTag: e.target.value })} />
                    </div>
                  </fieldset>
                )}

                <fieldset className="space-y-2 rounded border p-3">
                  <legend className="px-1 text-sm font-medium">Only if</legend>
                  {draft.conditions.map((condition, index) => (
                    <ConditionRow
                      key={index}
                      index={index}
                      condition={condition}
                      catalog={catalog}
                      trigger={trigger}
                      onChange={(next) => updateDraft({ conditions: draft.conditions.map((item, i) => (i === index ? next : item)) })}
                      onRemove={() => updateDraft({ conditions: draft.conditions.filter((_, i) => i !== index) })}
                    />
                  ))}
                  <Button
                    type="button"
                    variant="outline"
                    disabled={!canAddCondition}
                    onClick={() => updateDraft({ conditions: [...draft.conditions, { field: trigger?.condition_fields[0]?.field ?? '', operator: trigger?.condition_fields[0]?.operators[0] ?? '', value: '' }] })}
                  >
                    Add condition
                  </Button>
                </fieldset>

                <fieldset className="space-y-2 rounded border p-3">
                  <legend className="px-1 text-sm font-medium">Then</legend>
                  {draft.actions.map((action, index) => (
                    <ActionRow
                      key={index}
                      index={index}
                      action={action}
                      catalog={catalog}
                      trigger={trigger}
                      staff={staff}
                      onChange={(next) => updateDraft({ actions: draft.actions.map((item, i) => (i === index ? next : item)) })}
                      onRemove={() => updateDraft({ actions: draft.actions.filter((_, i) => i !== index) })}
                    />
                  ))}
                  <Button type="button" variant="outline" disabled={!canAddAction} onClick={() => updateDraft({ actions: [...draft.actions, newAction('send_sms')] })}>
                    Add action
                  </Button>
                </fieldset>

                <label className="flex items-center gap-2 text-sm">
                  <input id="automation-active" type="checkbox" checked={draft.isActive} onChange={(e) => updateDraft({ isActive: e.target.checked })} />
                  Turn this rule on
                </label>

                <div className="flex flex-wrap gap-2">
                  <Button type="submit" disabled={draft.actions.length === 0}>{editingId ? 'Save rule' : 'Create rule'}</Button>
                  {editingId && (
                    <Button type="button" variant="outline" onClick={() => resetBuilder(catalog)}>Cancel editing</Button>
                  )}
                </div>
              </form>
            </CardContent>
          </Card>
        ) : (
          <p className="rounded border p-3 text-sm text-gray-600">Only owners and managers can create or change rules.</p>
        )}

        <Card>
          <CardHeader>
            <CardTitle>Notifications {notices.unread > 0 ? `(${notices.unread} unread)` : ''}</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {notices.items.length === 0 && <p className="text-sm text-gray-500">No notifications.</p>}
            <ul aria-label="Automation notifications" className="space-y-2">
              {notices.items.map((notice) => (
                <li key={notice.id} className="rounded border p-2 text-sm">
                  <p className="font-medium">{notice.title}{notice.read_at ? '' : ' · new'}</p>
                  <p className="text-gray-700">{notice.body}</p>
                  <p className="text-xs text-gray-500">{formatTime(notice.created_at)}</p>
                  {!notice.read_at && (
                    <Button variant="outline" onClick={() => read(notice.id)}>Mark as read</Button>
                  )}
                </li>
              ))}
            </ul>
          </CardContent>
        </Card>
      </div>

      <div className="space-y-6">
        <Card>
          <CardHeader>
            <CardTitle>Rules</CardTitle>
          </CardHeader>
          <CardContent className="space-y-4">
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
            {message && <p role="status" className="text-sm text-green-700">{message}</p>}
            {rules.length === 0 && <p className="text-sm text-gray-500">No rules yet.</p>}
            {rules.map((rule) => (
              <div key={rule.id} className="space-y-2 rounded border p-3">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{rule.name}</span>
                  <span className="text-xs text-gray-500">{catalog.triggers.find((item) => item.key === rule.trigger)?.label ?? rule.trigger}</span>
                  <span className="text-xs text-gray-500">{rule.is_active ? 'On' : 'Paused'}</span>
                </div>
                <p className="text-xs text-gray-500">
                  Ran {rule.executions} time(s) · Last run {formatTime(rule.last_executed)}
                  {rule.trigger === 'schedule.recurring' && ` · Next run ${formatTime(rule.next_run_at)}`}
                </p>
                {canChange && (
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" onClick={() => edit(rule)}>Edit</Button>
                    <Button variant="outline" onClick={() => toggleActive(rule)}>{rule.is_active ? 'Pause' : 'Turn on'}</Button>
                    <Button variant="outline" onClick={() => remove(rule)}>Delete</Button>
                  </div>
                )}
              </div>
            ))}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Run history</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <Label htmlFor="automation-run-status">Status</Label>
              <select id="automation-run-status" className="rounded border p-2 text-sm" value={runStatus} onChange={(e) => setRunStatus(e.target.value)}>
                <option value="">All statuses</option>
                {RUN_STATUSES.map((status) => (
                  <option key={status} value={status}>{status}</option>
                ))}
              </select>
            </div>
            {runs.length === 0 && <p className="text-sm text-gray-500">No runs yet.</p>}
            {runs.map((run) => {
              const detail = details[run.id]
              return (
                <div key={run.id} className="space-y-2 rounded border p-3 text-sm">
                  <div className="flex flex-wrap items-center gap-2">
                    <span className="font-medium">{run.automation_name}</span>
                    <span className="text-xs uppercase text-gray-500">{run.status}</span>
                    <span className="text-xs text-gray-500">{formatTime(run.created_at)}</span>
                  </div>
                  {run.reason && <p className="text-xs text-gray-600">{run.reason}</p>}
                  {run.last_error && <p className="text-xs text-red-700">{run.last_error}</p>}
                  <div className="flex flex-wrap gap-2">
                    <Button variant="outline" onClick={() => toggleDetails(run)}>{detail ? 'Hide steps' : 'Show steps'}</Button>
                    {canChange && run.status === 'failed' && (
                      <Button variant="outline" onClick={() => retry(run)}>Retry</Button>
                    )}
                  </div>
                  {detail && (
                    <ol className="list-decimal space-y-1 pl-5 text-xs text-gray-700">
                      {detail.steps.map((step) => (
                        <li key={step.index}>
                          {step.action} · {step.status}
                          {step.detail ? ` · ${step.detail}` : ''}
                          {step.error ? ` · ${step.error}` : ''}
                        </li>
                      ))}
                    </ol>
                  )}
                </div>
              )
            })}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
