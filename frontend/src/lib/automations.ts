import api from '@/lib/api'

// Types mirror the API's automation schemas (backend/app/schemas/automations.py).

export type ConditionKind = 'text' | 'number' | 'list'

export interface CatalogField {
  field: string
  kind: ConditionKind
  operators: string[]
}

export interface CatalogTrigger {
  key: string
  label: string
  subject: string
  has_owner: boolean
  schedule: boolean
  condition_fields: CatalogField[]
  merge_fields: string[]
}

export interface CatalogAction {
  key: string
  label: string
}

export interface AutomationCatalog {
  triggers: CatalogTrigger[]
  actions: CatalogAction[]
  operators: string[]
  valueless_operators: string[]
  schedule_frequencies: string[]
  lead_statuses: string[]
  priorities: string[]
  update_fields: Record<string, Record<string, string[]>>
  max_conditions: number
  max_actions: number
}

export interface Condition {
  field: string
  operator: string
  value?: string | number | null
}

export interface AutomationRule {
  id: string
  name: string
  description: string | null
  trigger: string
  trigger_config: Record<string, unknown>
  conditions: Condition[]
  actions: Array<Record<string, unknown>>
  is_active: boolean
  executions: number
  last_executed: string | null
  next_run_at: string | null
  created_by: string | null
  created_at: string | null
  updated_at: string | null
}

export interface RuleList {
  total: number
  page: number
  page_size: number
  items: AutomationRule[]
}

export interface RunStep {
  index: number
  action: string
  status: string
  attempts: number
  detail: string | null
  error: string | null
  at: string | null
}

export interface AutomationRun {
  id: string
  automation_id: string | null
  automation_name: string
  trigger: string
  status: string
  reason: string | null
  subject_type: string | null
  subject_id: string | null
  contact_id: string | null
  attempts: number
  manual_retries: number
  last_error: string | null
  created_at: string
  updated_at: string
  completed_at: string | null
}

export interface AutomationRunDetail extends AutomationRun {
  steps: RunStep[]
}

export interface RunList {
  total: number
  page: number
  page_size: number
  items: AutomationRun[]
}

export interface Notice {
  id: string
  run_id: string | null
  title: string
  body: string
  read_at: string | null
  created_at: string
}

export interface NoticeList {
  unread: number
  items: Notice[]
}

export interface RunFilters {
  automationId?: string
  status?: string
}

export interface RuleBody {
  name: string
  description: string | null
  trigger: string
  trigger_config: Record<string, unknown>
  conditions: Condition[]
  actions: Array<Record<string, unknown>>
  is_active: boolean
}

// Builder state. The form keeps text as typed and converts it only when the request is built.

export interface ConditionDraft {
  field: string
  operator: string
  value: string
}

export const OWNER_RECIPIENT = 'owner'

export type ActionDraft =
  | { type: 'send_sms'; body: string }
  | { type: 'send_email'; subject: string; body: string }
  | { type: 'create_task'; title: string; dueInHours: string; assignToOwner: boolean }
  | { type: 'update_field'; target: 'contact' | 'lead'; field: string; value: string }
  | { type: 'notify_user'; recipient: string; title: string; body: string }

export interface RuleDraft {
  name: string
  description: string
  trigger: string
  frequency: 'hourly' | 'daily'
  time: string
  segmentTag: string
  isActive: boolean
  conditions: ConditionDraft[]
  actions: ActionDraft[]
}

export const DEFAULT_TIME = '09:00'

// Requests

export async function fetchCatalog(): Promise<AutomationCatalog> {
  const { data } = await api.get<AutomationCatalog>('/v1/automations/catalog')
  return data
}

export async function fetchRules(): Promise<RuleList> {
  const { data } = await api.get<RuleList>('/v1/automations', { params: { page_size: 100 } })
  return data
}

export async function createRule(body: RuleBody): Promise<AutomationRule> {
  const { data } = await api.post<AutomationRule>('/v1/automations', body)
  return data
}

export async function updateRule(id: string, body: Partial<RuleBody>): Promise<AutomationRule> {
  const { data } = await api.patch<AutomationRule>(`/v1/automations/${id}`, body)
  return data
}

export async function deleteRule(id: string): Promise<void> {
  await api.delete(`/v1/automations/${id}`)
}

export async function fetchRuns(filters: RunFilters = {}): Promise<RunList> {
  const params: Record<string, string | number> = { page_size: 50 }
  if (filters.automationId) params.automation_id = filters.automationId
  if (filters.status) params.status = filters.status
  const { data } = await api.get<RunList>('/v1/automations/runs', { params })
  return data
}

export async function fetchRunDetail(id: string): Promise<AutomationRunDetail> {
  const { data } = await api.get<AutomationRunDetail>(`/v1/automations/runs/${id}`)
  return data
}

export async function retryRun(id: string): Promise<AutomationRunDetail> {
  const { data } = await api.post<AutomationRunDetail>(`/v1/automations/runs/${id}/retry`)
  return data
}

export async function fetchNotifications(): Promise<NoticeList> {
  const { data } = await api.get<NoticeList>('/v1/automations/notifications')
  return data
}

export async function markNotificationRead(id: string): Promise<Notice> {
  const { data } = await api.post<Notice>(`/v1/automations/notifications/${id}/read`)
  return data
}

// Catalog lookups

export function triggerSpec(catalog: AutomationCatalog, key: string): CatalogTrigger | undefined {
  return catalog.triggers.find((trigger) => trigger.key === key)
}

export function conditionKind(catalog: AutomationCatalog, trigger: string, field: string): ConditionKind | undefined {
  return triggerSpec(catalog, trigger)?.condition_fields.find((item) => item.field === field)?.kind
}

export function emptyDraft(catalog: AutomationCatalog): RuleDraft {
  return {
    name: '',
    description: '',
    trigger: catalog.triggers[0]?.key ?? '',
    frequency: 'daily',
    time: DEFAULT_TIME,
    segmentTag: '',
    isActive: true,
    conditions: [],
    actions: [],
  }
}

export function newAction(type: ActionDraft['type']): ActionDraft {
  switch (type) {
    case 'send_sms':
      return { type, body: '' }
    case 'send_email':
      return { type, subject: '', body: '' }
    case 'create_task':
      return { type, title: '', dueInHours: '', assignToOwner: false }
    case 'update_field':
      return { type, target: 'contact', field: 'priority', value: 'high' }
    case 'notify_user':
      return { type, recipient: OWNER_RECIPIENT, title: '', body: '' }
  }
}

// Conversion between the builder and the API

function text(value: unknown): string {
  return typeof value === 'string' ? value : value === null || value === undefined ? '' : String(value)
}

function conditionValue(catalog: AutomationCatalog, trigger: string, condition: ConditionDraft): string | number | undefined {
  if (catalog.valueless_operators.includes(condition.operator)) return undefined
  if (conditionKind(catalog, trigger, condition.field) === 'number') return Number(condition.value)
  return condition.value.trim()
}

function buildCondition(catalog: AutomationCatalog, trigger: string, condition: ConditionDraft): Condition {
  const value = conditionValue(catalog, trigger, condition)
  return value === undefined
    ? { field: condition.field, operator: condition.operator }
    : { field: condition.field, operator: condition.operator, value }
}

function buildTriggerConfig(draft: RuleDraft, spec: CatalogTrigger | undefined): Record<string, unknown> {
  if (!spec?.schedule) return {}
  const segment = draft.segmentTag.trim() ? { tag: draft.segmentTag.trim() } : {}
  return draft.frequency === 'daily'
    ? { frequency: 'daily', time: draft.time, segment }
    : { frequency: 'hourly', segment }
}

function buildAction(action: ActionDraft): Record<string, unknown> {
  switch (action.type) {
    case 'send_sms':
      return { type: 'send_sms', body: action.body.trim() }
    case 'send_email':
      return { type: 'send_email', subject: action.subject.trim(), body: action.body.trim() }
    case 'create_task': {
      const built: Record<string, unknown> = { type: 'create_task', title: action.title.trim(), assign_to_owner: action.assignToOwner }
      if (action.dueInHours.trim()) built.due_in_hours = Number(action.dueInHours)
      return built
    }
    case 'update_field':
      return { type: 'update_field', target: action.target, field: action.field, value: action.value }
    case 'notify_user': {
      const recipient = action.recipient === OWNER_RECIPIENT ? { notify_owner: true } : { user_id: action.recipient }
      return { type: 'notify_user', ...recipient, title: action.title.trim(), body: action.body.trim() }
    }
  }
}

/** The request body for a rule, built from the builder state. Fields the person left blank are not sent. */
export function buildRuleBody(draft: RuleDraft, catalog: AutomationCatalog): RuleBody {
  const spec = triggerSpec(catalog, draft.trigger)
  return {
    name: draft.name.trim(),
    description: draft.description.trim() || null,
    trigger: draft.trigger,
    trigger_config: buildTriggerConfig(draft, spec),
    conditions: draft.conditions.map((condition) => buildCondition(catalog, draft.trigger, condition)),
    actions: draft.actions.map(buildAction),
    is_active: draft.isActive,
  }
}

/** The builder state for an existing rule, so it can be edited and saved again. */
export function draftFromRule(rule: AutomationRule): RuleDraft {
  const config = rule.trigger_config
  const segment = (config.segment ?? {}) as { tag?: unknown }
  return {
    name: rule.name,
    description: rule.description ?? '',
    trigger: rule.trigger,
    frequency: config.frequency === 'hourly' ? 'hourly' : 'daily',
    time: text(config.time) || DEFAULT_TIME,
    segmentTag: text(segment.tag),
    isActive: rule.is_active,
    conditions: rule.conditions.map((condition) => ({
      field: condition.field,
      operator: condition.operator,
      value: text(condition.value),
    })),
    actions: rule.actions.map(actionFromRule),
  }
}

function actionFromRule(action: Record<string, unknown>): ActionDraft {
  switch (action.type) {
    case 'send_sms':
      return { type: 'send_sms', body: text(action.body) }
    case 'send_email':
      return { type: 'send_email', subject: text(action.subject), body: text(action.body) }
    case 'update_field':
      return {
        type: 'update_field',
        target: action.target === 'lead' ? 'lead' : 'contact',
        field: text(action.field),
        value: text(action.value),
      }
    case 'notify_user':
      return {
        type: 'notify_user',
        recipient: action.notify_owner ? OWNER_RECIPIENT : text(action.user_id),
        title: text(action.title),
        body: text(action.body),
      }
    default:
      return {
        type: 'create_task',
        title: text(action.title),
        dueInHours: action.due_in_hours === null || action.due_in_hours === undefined ? '' : text(action.due_in_hours),
        assignToOwner: action.assign_to_owner === true,
      }
  }
}
