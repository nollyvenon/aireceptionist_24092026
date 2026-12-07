import api from '@/lib/api'
import {
  AutomationCatalog,
  AutomationRule,
  OWNER_RECIPIENT,
  RuleDraft,
  buildRuleBody,
  conditionKind,
  createRule,
  deleteRule,
  draftFromRule,
  emptyDraft,
  fetchCatalog,
  fetchNotifications,
  fetchRunDetail,
  fetchRules,
  fetchRuns,
  markNotificationRead,
  newAction,
  retryRun,
  triggerSpec,
  updateRule,
} from '@/lib/automations'

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { get: jest.fn(), post: jest.fn(), patch: jest.fn(), delete: jest.fn() },
}))

const mockApi = api as unknown as { get: jest.Mock; post: jest.Mock; patch: jest.Mock; delete: jest.Mock }

const catalog: AutomationCatalog = {
  triggers: [
    {
      key: 'lead.created',
      label: 'A new lead is created',
      subject: 'lead',
      has_owner: true,
      schedule: false,
      condition_fields: [
        { field: 'lead.status', kind: 'text', operators: ['eq', 'neq', 'contains', 'is_set', 'is_not_set'] },
        { field: 'lead.score', kind: 'number', operators: ['eq', 'gt', 'lt', 'is_set', 'is_not_set'] },
      ],
      merge_fields: ['lead.first_name', 'contact.first_name'],
    },
    {
      key: 'call.missed',
      label: 'A call is missed',
      subject: 'call',
      has_owner: false,
      schedule: false,
      condition_fields: [{ field: 'call.direction', kind: 'text', operators: ['eq'] }],
      merge_fields: ['call.from_number'],
    },
    {
      key: 'schedule.recurring',
      label: 'On a schedule',
      subject: 'contact',
      has_owner: false,
      schedule: true,
      condition_fields: [{ field: 'contact.priority', kind: 'text', operators: ['eq', 'is_set', 'is_not_set'] }],
      merge_fields: ['contact.first_name'],
    },
  ],
  actions: [
    { key: 'send_sms', label: 'Send a text message' },
    { key: 'send_email', label: 'Send an email' },
    { key: 'create_task', label: 'Create a task' },
    { key: 'update_field', label: 'Update a field' },
    { key: 'notify_user', label: 'Notify a staff member' },
  ],
  operators: ['contains', 'eq', 'gt', 'gte', 'is_not_set', 'is_set', 'lt', 'lte', 'neq'],
  valueless_operators: ['is_set', 'is_not_set'],
  schedule_frequencies: ['hourly', 'daily'],
  lead_statuses: ['new', 'contacted'],
  priorities: ['high', 'medium', 'low'],
  update_fields: {
    contact: { lead_status: ['new', 'contacted'], priority: ['high', 'medium', 'low'] },
    lead: { status: ['new', 'contacted'] },
  },
  max_conditions: 10,
  max_actions: 10,
}

function draft(overrides: Partial<RuleDraft> = {}): RuleDraft {
  return { ...emptyDraft(catalog), name: 'Welcome', ...overrides }
}

beforeEach(() => {
  mockApi.get.mockReset()
  mockApi.post.mockReset()
  mockApi.patch.mockReset()
  mockApi.delete.mockReset()
})

describe('buildRuleBody', () => {
  it('builds an event rule with conditions and every action type', () => {
    const body = buildRuleBody(
      draft({
        description: '  Greets new leads  ',
        conditions: [
          { field: 'lead.status', operator: 'eq', value: '  new  ' },
          { field: 'lead.score', operator: 'gt', value: '40' },
          { field: 'lead.status', operator: 'is_set', value: 'ignored' },
        ],
        actions: [
          { type: 'send_sms', body: '  Hi {{lead.first_name}}  ' },
          { type: 'send_email', subject: ' Hello ', body: ' Welcome ' },
          { type: 'create_task', title: ' Call ', dueInHours: '24', assignToOwner: true },
          { type: 'update_field', target: 'lead', field: 'status', value: 'contacted' },
          { type: 'notify_user', recipient: OWNER_RECIPIENT, title: ' New lead ', body: ' Please review ' },
        ],
      }),
      catalog,
    )

    expect(body).toEqual({
      name: 'Welcome',
      description: 'Greets new leads',
      trigger: 'lead.created',
      trigger_config: {},
      conditions: [
        { field: 'lead.status', operator: 'eq', value: 'new' },
        { field: 'lead.score', operator: 'gt', value: 40 },
        { field: 'lead.status', operator: 'is_set' },
      ],
      actions: [
        { type: 'send_sms', body: 'Hi {{lead.first_name}}' },
        { type: 'send_email', subject: 'Hello', body: 'Welcome' },
        { type: 'create_task', title: 'Call', assign_to_owner: true, due_in_hours: 24 },
        { type: 'update_field', target: 'lead', field: 'status', value: 'contacted' },
        { type: 'notify_user', notify_owner: true, title: 'New lead', body: 'Please review' },
      ],
      is_active: true,
    })
  })

  it('sends a daily schedule with its time and segment, and an hourly one without a time', () => {
    const daily = buildRuleBody(
      draft({ trigger: 'schedule.recurring', frequency: 'daily', time: '08:30', segmentTag: ' vip ' }),
      catalog,
    )
    expect(daily.trigger_config).toEqual({ frequency: 'daily', time: '08:30', segment: { tag: 'vip' } })
    expect(daily.description).toBeNull()

    const hourly = buildRuleBody(draft({ trigger: 'schedule.recurring', frequency: 'hourly', segmentTag: '  ' }), catalog)
    expect(hourly.trigger_config).toEqual({ frequency: 'hourly', segment: {} })
  })

  it('sends a notification to a chosen staff member and a create_task with no due time', () => {
    const body = buildRuleBody(
      draft({
        trigger: 'call.missed',
        actions: [
          { type: 'notify_user', recipient: 'user-2', title: 'Missed', body: 'Call back' },
          { type: 'create_task', title: 'Ring back', dueInHours: '  ', assignToOwner: false },
        ],
        isActive: false,
      }),
      catalog,
    )
    expect(body.actions).toEqual([
      { type: 'notify_user', user_id: 'user-2', title: 'Missed', body: 'Call back' },
      { type: 'create_task', title: 'Ring back', assign_to_owner: false },
    ])
    expect(body.is_active).toBe(false)
  })
})

describe('draftFromRule', () => {
  const rule: AutomationRule = {
    id: 'rule-1',
    name: 'Daily check-in',
    description: null,
    trigger: 'schedule.recurring',
    trigger_config: { frequency: 'daily', time: '17:45', segment: { tag: 'vip' } },
    conditions: [{ field: 'contact.priority', operator: 'eq', value: 'high' }],
    actions: [
      { type: 'create_task', title: 'Check in', due_in_hours: 4, assign_to_owner: false },
      { type: 'send_sms', body: 'Hello' },
      { type: 'send_email', subject: 'Hi', body: 'Body' },
      { type: 'update_field', target: 'contact', field: 'priority', value: 'low' },
      { type: 'notify_user', user_id: 'user-9', title: 'Heads up', body: 'Check in' },
    ],
    is_active: true,
    executions: 3,
    last_executed: null,
    next_run_at: null,
    created_by: null,
    created_at: null,
    updated_at: null,
  }

  it('turns a saved rule back into builder state', () => {
    expect(draftFromRule(rule)).toEqual({
      name: 'Daily check-in',
      description: '',
      trigger: 'schedule.recurring',
      frequency: 'daily',
      time: '17:45',
      segmentTag: 'vip',
      isActive: true,
      conditions: [{ field: 'contact.priority', operator: 'eq', value: 'high' }],
      actions: [
        { type: 'create_task', title: 'Check in', dueInHours: '4', assignToOwner: false },
        { type: 'send_sms', body: 'Hello' },
        { type: 'send_email', subject: 'Hi', body: 'Body' },
        { type: 'update_field', target: 'contact', field: 'priority', value: 'low' },
        { type: 'notify_user', recipient: 'user-9', title: 'Heads up', body: 'Check in' },
      ],
    })
  })

  it('saves back to the same request it was read from', () => {
    const body = buildRuleBody(draftFromRule(rule), catalog)
    expect(body.trigger_config).toEqual(rule.trigger_config)
    expect(body.conditions).toEqual(rule.conditions)
    expect(body.actions).toEqual(rule.actions)
  })

  it('fills in defaults for an hourly rule with no segment and for values that are missing', () => {
    const sparse: AutomationRule = {
      ...rule,
      trigger: 'lead.created',
      trigger_config: { frequency: 'hourly' },
      conditions: [
        { field: 'lead.score', operator: 'gt', value: 5 },
        { field: 'lead.status', operator: 'is_set', value: null },
      ],
      actions: [
        { type: 'create_task', title: 'Follow up', due_in_hours: null },
        { type: 'update_field', target: 'lead', field: 'status', value: 'new' },
        { type: 'notify_user', notify_owner: true, title: 'Lead', body: 'New' },
      ],
    }
    const built = draftFromRule(sparse)
    expect(built.frequency).toBe('hourly')
    expect(built.time).toBe('09:00')
    expect(built.segmentTag).toBe('')
    expect(built.conditions).toEqual([
      { field: 'lead.score', operator: 'gt', value: '5' },
      { field: 'lead.status', operator: 'is_set', value: '' },
    ])
    expect(built.actions).toEqual([
      { type: 'create_task', title: 'Follow up', dueInHours: '', assignToOwner: false },
      { type: 'update_field', target: 'lead', field: 'status', value: 'new' },
      { type: 'notify_user', recipient: OWNER_RECIPIENT, title: 'Lead', body: 'New' },
    ])
  })

  it('reads an unknown action as a task and a contact update as the contact', () => {
    const odd: AutomationRule = {
      ...rule,
      actions: [
        { type: 'unknown_future_step', title: 'Kept' },
        { type: 'update_field', target: 'lead', field: 'status', value: 'new' },
        { type: 'update_field', target: 'mystery', field: 'priority', value: 'high' },
        { type: 'create_task', title: 'Assigned', assign_to_owner: true },
      ],
    }
    const built = draftFromRule(odd)
    expect(built.actions[0]).toEqual({ type: 'create_task', title: 'Kept', dueInHours: '', assignToOwner: false })
    expect(built.actions[1]).toEqual({ type: 'update_field', target: 'lead', field: 'status', value: 'new' })
    expect(built.actions[2]).toEqual({ type: 'update_field', target: 'contact', field: 'priority', value: 'high' })
    expect(built.actions[3]).toEqual({ type: 'create_task', title: 'Assigned', dueInHours: '', assignToOwner: true })
  })

  it('keeps the description and the time when the rule has them', () => {
    const built = draftFromRule({ ...rule, description: 'Keep it warm', trigger_config: { frequency: 'daily', time: '07:00' } })
    expect(built.description).toBe('Keep it warm')
    expect(built.time).toBe('07:00')
    expect(built.segmentTag).toBe('')
  })
})

describe('builder helpers', () => {
  it('starts a draft on the first trigger, daily at nine', () => {
    expect(emptyDraft(catalog)).toEqual({
      name: '',
      description: '',
      trigger: 'lead.created',
      frequency: 'daily',
      time: '09:00',
      segmentTag: '',
      isActive: true,
      conditions: [],
      actions: [],
    })
    expect(emptyDraft({ ...catalog, triggers: [] }).trigger).toBe('')
  })

  it('creates each action type with its blank fields', () => {
    expect(newAction('send_sms')).toEqual({ type: 'send_sms', body: '' })
    expect(newAction('send_email')).toEqual({ type: 'send_email', subject: '', body: '' })
    expect(newAction('create_task')).toEqual({ type: 'create_task', title: '', dueInHours: '', assignToOwner: false })
    expect(newAction('update_field')).toEqual({ type: 'update_field', target: 'contact', field: 'priority', value: 'high' })
    expect(newAction('notify_user')).toEqual({ type: 'notify_user', recipient: OWNER_RECIPIENT, title: '', body: '' })
  })

  it('looks up triggers and the kind of a condition field', () => {
    expect(triggerSpec(catalog, 'call.missed')?.label).toBe('A call is missed')
    expect(triggerSpec(catalog, 'ticket.created')).toBeUndefined()
    expect(conditionKind(catalog, 'lead.created', 'lead.score')).toBe('number')
    expect(conditionKind(catalog, 'lead.created', 'lead.unknown')).toBeUndefined()
    expect(conditionKind(catalog, 'ticket.created', 'lead.score')).toBeUndefined()
  })
})

describe('requests', () => {
  it('loads the catalog and the rules', async () => {
    mockApi.get.mockResolvedValueOnce({ data: catalog }).mockResolvedValueOnce({ data: { total: 0, page: 1, page_size: 100, items: [] } })
    await expect(fetchCatalog()).resolves.toEqual(catalog)
    await expect(fetchRules()).resolves.toEqual({ total: 0, page: 1, page_size: 100, items: [] })
    expect(mockApi.get).toHaveBeenNthCalledWith(1, '/v1/automations/catalog')
    expect(mockApi.get).toHaveBeenNthCalledWith(2, '/v1/automations', { params: { page_size: 100 } })
  })

  it('creates, updates and deletes rules', async () => {
    const saved = { id: 'rule-1' }
    mockApi.post.mockResolvedValueOnce({ data: saved })
    mockApi.patch.mockResolvedValueOnce({ data: saved })
    mockApi.delete.mockResolvedValueOnce({ data: {} })
    await expect(createRule(buildRuleBody(draft(), catalog))).resolves.toEqual(saved)
    await expect(updateRule('rule-1', { is_active: false })).resolves.toEqual(saved)
    await expect(deleteRule('rule-1')).resolves.toBeUndefined()
    expect(mockApi.post).toHaveBeenCalledWith('/v1/automations', expect.objectContaining({ name: 'Welcome' }))
    expect(mockApi.patch).toHaveBeenCalledWith('/v1/automations/rule-1', { is_active: false })
    expect(mockApi.delete).toHaveBeenCalledWith('/v1/automations/rule-1')
  })

  it('reads the run log with and without its filters', async () => {
    mockApi.get.mockResolvedValue({ data: { total: 0, page: 1, page_size: 50, items: [] } })
    await fetchRuns()
    await fetchRuns({ status: 'failed', automationId: 'rule-1' })
    expect(mockApi.get).toHaveBeenNthCalledWith(1, '/v1/automations/runs', { params: { page_size: 50 } })
    expect(mockApi.get).toHaveBeenNthCalledWith(2, '/v1/automations/runs', {
      params: { page_size: 50, automation_id: 'rule-1', status: 'failed' },
    })
  })

  it('reads a run, retries it, and manages notifications', async () => {
    mockApi.get.mockResolvedValueOnce({ data: { id: 'run-1', steps: [] } }).mockResolvedValueOnce({ data: { unread: 0, items: [] } })
    mockApi.post.mockResolvedValueOnce({ data: { id: 'run-1', steps: [] } }).mockResolvedValueOnce({ data: { id: 'n-1' } })
    await expect(fetchRunDetail('run-1')).resolves.toEqual({ id: 'run-1', steps: [] })
    await expect(retryRun('run-1')).resolves.toEqual({ id: 'run-1', steps: [] })
    await expect(fetchNotifications()).resolves.toEqual({ unread: 0, items: [] })
    await expect(markNotificationRead('n-1')).resolves.toEqual({ id: 'n-1' })
    expect(mockApi.post).toHaveBeenNthCalledWith(1, '/v1/automations/runs/run-1/retry')
    expect(mockApi.post).toHaveBeenNthCalledWith(2, '/v1/automations/notifications/n-1/read')
  })
})
