import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import AutomationsPage from '@/app/dashboard/automations/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()
const mockDelete = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

// describeError only reads the detail from errors axios recognises, so the fakes carry isAxiosError.
// Always build these lazily (inside mockImplementation or an override) so no rejection exists before it is awaited.
const apiError = (detail: unknown) => Promise.reject({ isAxiosError: true, response: { data: { detail } } })

const catalog = {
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

const welcome = {
  id: 'rule-1',
  name: 'Welcome',
  description: null,
  trigger: 'lead.created',
  trigger_config: {},
  conditions: [],
  actions: [{ type: 'send_sms', body: 'Hi' }],
  is_active: true,
  executions: 2,
  last_executed: null,
  next_run_at: null,
  created_by: null,
  created_at: null,
  updated_at: null,
}

const dailyVip = {
  ...welcome,
  id: 'rule-2',
  name: 'Daily VIP check',
  trigger: 'schedule.recurring',
  trigger_config: { frequency: 'daily', time: '09:00', segment: { tag: 'vip' } },
  actions: [{ type: 'create_task', title: 'Check in' }],
  is_active: false,
  executions: 0,
  next_run_at: '2026-12-05T09:00:00',
}

const failedRun = {
  id: 'run-1',
  automation_id: 'rule-1',
  automation_name: 'Welcome',
  trigger: 'lead.created',
  status: 'failed',
  reason: null,
  subject_type: 'lead',
  subject_id: null,
  contact_id: null,
  attempts: 4,
  manual_retries: 0,
  last_error: 'carrier is down',
  created_at: '2026-12-04T08:00:00',
  updated_at: '2026-12-04T08:05:00',
  completed_at: null,
}

const skippedRun = {
  ...failedRun,
  id: 'run-2',
  status: 'skipped',
  reason: 'The conditions were not met',
  last_error: null,
  attempts: 0,
}

const runDetail = {
  ...failedRun,
  steps: [
    { index: 0, action: 'create_task', status: 'succeeded', attempts: 1, detail: 'Task t1 created', error: null, at: null },
    { index: 1, action: 'send_sms', status: 'failed', attempts: 4, detail: null, error: 'carrier is down', at: null },
  ],
}

const notices = {
  unread: 1,
  items: [
    { id: 'n-1', run_id: 'run-1', title: 'New lead Ada', body: 'Globex came in', read_at: null, created_at: '2026-12-04T08:00:00' },
    { id: 'n-2', run_id: null, title: 'Older', body: 'Done', read_at: '2026-12-04T09:00:00Z', created_at: '2026-12-03T08:00:00' },
  ],
}

const staff = [
  { id: 'user-2', first_name: 'Grace', last_name: 'Hopper', email: 'grace@example.com', is_active: true },
  { id: 'user-3', first_name: 'Old', last_name: 'Member', email: 'old@example.com', is_active: false },
]

function serve(overrides: Record<string, () => Promise<unknown>> = {}, role = 'manager') {
  mockGet.mockImplementation((url: string) => {
    if (overrides[url]) return overrides[url]()
    const responses: Record<string, unknown> = {
      '/v1/automations/catalog': catalog,
      '/v1/automations': { total: 2, page: 1, page_size: 100, items: [welcome, dailyVip] },
      '/v1/automations/runs': { total: 2, page: 1, page_size: 50, items: [failedRun, skippedRun] },
      '/v1/automations/notifications': notices,
      '/v1/auth/me': { role },
      '/v1/users': staff,
      '/v1/automations/runs/run-1': runDetail,
    }
    return Promise.resolve({ data: responses[url] })
  })
}

async function renderPage(role = 'manager', overrides: Record<string, () => Promise<unknown>> = {}) {
  serve(overrides, role)
  render(<AutomationsPage />)
  // "Welcome" also appears as the automation name on both runs, so wait for any match.
  await screen.findAllByText('Welcome')
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  mockDelete.mockReset()
  mockPost.mockResolvedValue({ data: {} })
  mockPatch.mockResolvedValue({ data: {} })
  mockDelete.mockResolvedValue({ data: {} })
})

afterEach(() => {
  jest.restoreAllMocks()
})

describe('automations page', () => {
  it('shows a loading message until the catalog arrives', async () => {
    serve()
    render(<AutomationsPage />)
    expect(screen.getByText('Loading automations…')).toBeInTheDocument()
    await screen.findAllByText('Welcome')
  })

  it('lists the rules, the run history and the notifications for a manager', async () => {
    await renderPage()

    expect(screen.getByText('Daily VIP check')).toBeInTheDocument()
    expect(screen.getByText('Paused')).toBeInTheDocument()
    expect(screen.getByText('The conditions were not met')).toBeInTheDocument()
    expect(screen.getByText(/New lead Ada/)).toBeInTheDocument()
    expect(screen.getByText('Notifications (1 unread)')).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Mark as read' })).toBeInTheDocument()
    expect(screen.getByRole('button', { name: 'Retry' })).toBeInTheDocument()
  })

  it('shows a read-only view to a receptionist, with no builder and no changes', async () => {
    await renderPage('receptionist')

    expect(screen.getByText('Only owners and managers can create or change rules.')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Create rule' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Edit' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Retry' })).not.toBeInTheDocument()
  })

  it('reports a failed load with the server message', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/automations/catalog' ? apiError('Not found') : Promise.resolve({ data: {} }),
    )
    render(<AutomationsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Not found')
  })

  it('creates an event rule with a condition and a text message', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Welcome back' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    fireEvent.change(screen.getByLabelText('Condition 1 value'), { target: { value: 'new' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hi {{lead.first_name}}' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/automations', {
        name: 'Welcome back',
        description: null,
        trigger: 'lead.created',
        trigger_config: {},
        conditions: [{ field: 'lead.status', operator: 'eq', value: 'new' }],
        actions: [{ type: 'send_sms', body: 'Hi {{lead.first_name}}' }],
        is_active: true,
      }),
    )
    expect(await screen.findByText('Rule created.')).toBeInTheDocument()
  })

  it('creates a daily schedule at a set time for everyone', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Morning check' } })
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'schedule.recurring' } })
    expect(screen.getByLabelText('How often')).toHaveValue('daily')
    fireEvent.change(screen.getByLabelText('Time (workspace time zone)'), { target: { value: '08:00' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'create_task' } })
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: 'Check in' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({
          trigger: 'schedule.recurring',
          trigger_config: { frequency: 'daily', time: '08:00', segment: {} },
          actions: [{ type: 'create_task', title: 'Check in', assign_to_owner: false }],
        }),
      ),
    )
  })

  it('creates an hourly schedule for a tag and hides the time field', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Hourly sweep' } })
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'schedule.recurring' } })
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'hourly' } })
    expect(screen.queryByLabelText('Time (workspace time zone)')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Contacts with tag (optional)'), { target: { value: 'vip' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hello' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({
          trigger: 'schedule.recurring',
          trigger_config: { frequency: 'hourly', segment: { tag: 'vip' } },
          actions: [{ type: 'send_sms', body: 'Hello' }],
        }),
      ),
    )
  })

  it('builds a number condition with a number value, then removes a condition', async () => {
    await renderPage()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Score rule' } })

    fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    fireEvent.change(screen.getByLabelText('Condition 1 field'), { target: { value: 'lead.score' } })
    expect(screen.getByLabelText('Condition 1 operator')).toHaveValue('eq')
    expect(screen.getByLabelText('Condition 1 value')).toHaveAttribute('type', 'number')
    fireEvent.change(screen.getByLabelText('Condition 1 operator'), { target: { value: 'is_set' } })
    expect(screen.queryByLabelText('Condition 1 value')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Condition 1 operator'), { target: { value: 'gt' } })
    fireEvent.change(screen.getByLabelText('Condition 1 value'), { target: { value: '40' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove condition 2' }))
    expect(screen.queryByLabelText('Condition 2 field')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({ conditions: [{ field: 'lead.score', operator: 'gt', value: 40 }] }),
      ),
    )
  })

  it('builds each kind of action, including a staff member and the owner of the record', async () => {
    await renderPage()
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Every action' } })

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'send_email' } })
    fireEvent.change(screen.getByLabelText('Email subject'), { target: { value: 'Hello' } })
    fireEvent.change(screen.getByLabelText('Email body'), { target: { value: 'Thanks' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 2'), { target: { value: 'create_task' } })
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: 'Follow up' } })
    fireEvent.change(screen.getByLabelText('Due in hours (optional)'), { target: { value: '2' } })
    fireEvent.click(screen.getByLabelText('Assign to the owner of the record'))
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 3'), { target: { value: 'update_field' } })
    fireEvent.change(screen.getByLabelText('Record to update'), { target: { value: 'lead' } })
    fireEvent.change(screen.getByLabelText('Field to set'), { target: { value: 'status' } })
    fireEvent.change(screen.getByLabelText('New value'), { target: { value: 'contacted' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 4'), { target: { value: 'notify_user' } })
    const recipient = screen.getByLabelText('Notify') as HTMLSelectElement
    expect(within(recipient).queryByText('Old Member')).not.toBeInTheDocument()
    fireEvent.change(recipient, { target: { value: 'user-2' } })
    fireEvent.change(screen.getByLabelText('Notification title'), { target: { value: 'Lead' } })
    fireEvent.change(screen.getByLabelText('Notification text'), { target: { value: 'Please review' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({
          actions: [
            { type: 'send_email', subject: 'Hello', body: 'Thanks' },
            { type: 'create_task', title: 'Follow up', assign_to_owner: true, due_in_hours: 2 },
            { type: 'update_field', target: 'lead', field: 'status', value: 'contacted' },
            { type: 'notify_user', user_id: 'user-2', title: 'Lead', body: 'Please review' },
          ],
        }),
      ),
    )
  })

  it('removes actions that a new trigger cannot use and says so', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'notify_user' } })
    expect(screen.getByRole('option', { name: 'The owner of the record' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'call.missed' } })

    expect(await screen.findByText('Some actions were removed because they do not apply to the new trigger.')).toBeInTheDocument()
    expect(screen.queryByLabelText('Action 1')).not.toBeInTheDocument()
  })

  it('keeps actions that still apply when the trigger changes, with no notice', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hi' } })
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'call.missed' } })

    expect(screen.getByLabelText('Text message')).toHaveValue('Hi')
    expect(screen.queryByText('Some actions were removed because they do not apply to the new trigger.')).not.toBeInTheDocument()
  })

  it('drops a lead update when the trigger moves to a call', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'update_field' } })
    fireEvent.change(screen.getByLabelText('Record to update'), { target: { value: 'lead' } })
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'call.missed' } })

    expect(screen.queryByLabelText('Action 1')).not.toBeInTheDocument()
    expect(screen.getByText('Some actions were removed because they do not apply to the new trigger.')).toBeInTheDocument()
  })

  it('offers only the contact for a call trigger and the contact or lead for a lead trigger', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'call.missed' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'update_field' } })
    const target = screen.getByLabelText('Record to update') as HTMLSelectElement
    expect(within(target).getAllByRole('option').map((option) => option.textContent)).toEqual(['contact'])
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'lead.created' } })
    const leadTarget = screen.getByLabelText('Record to update') as HTMLSelectElement
    expect(within(leadTarget).getAllByRole('option').map((option) => option.textContent)).toEqual(['contact', 'lead'])
  })

  it('shows the server message when the rule is refused', async () => {
    await renderPage()
    mockPost.mockImplementationOnce(() => apiError([{ msg: 'Condition 1: unknown field' }]))

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Bad' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Condition 1: unknown field')
  })

  it('loads a rule into the builder, saves it, and cancels an edit', async () => {
    await renderPage()

    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
    expect(screen.getByText('Edit rule')).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Welcome')
    fireEvent.click(screen.getByRole('button', { name: 'Save rule' }))

    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/automations/rule-1', expect.objectContaining({ name: 'Welcome' })))
    expect(await screen.findByText('Rule saved.')).toBeInTheDocument()

    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[1])
    fireEvent.click(screen.getByRole('button', { name: 'Cancel editing' }))
    expect(screen.getByText('New rule')).toBeInTheDocument()
  })

  it('pauses and turns on a rule', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))
    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/automations/rule-1', { is_active: false }))
    expect(await screen.findByText('Rule paused.')).toBeInTheDocument()

    fireEvent.click(screen.getByRole('button', { name: 'Turn on' }))
    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/automations/rule-2', { is_active: true }))
    expect(await screen.findByText('Rule turned on.')).toBeInTheDocument()
  })

  it('reports a failed pause', async () => {
    await renderPage()
    mockPatch.mockImplementationOnce(() => apiError('The rule is locked'))

    fireEvent.click(screen.getByRole('button', { name: 'Pause' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The rule is locked')
  })

  it('deletes a rule only when it is confirmed, and resets the builder if it was being edited', async () => {
    await renderPage()
    const confirm = jest.spyOn(window, 'confirm').mockReturnValueOnce(false).mockReturnValueOnce(true)

    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[0])
    expect(mockDelete).not.toHaveBeenCalled()

    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[0])

    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('/v1/automations/rule-1'))
    expect(confirm).toHaveBeenCalledTimes(2)
    expect(await screen.findByText('Rule deleted.')).toBeInTheDocument()
    expect(screen.getByText('New rule')).toBeInTheDocument()
  })

  it('reports a failed delete', async () => {
    await renderPage()
    jest.spyOn(window, 'confirm').mockReturnValue(true)
    mockDelete.mockImplementationOnce(() => apiError('Try again later'))

    fireEvent.click(screen.getAllByRole('button', { name: 'Delete' })[1])

    expect(await screen.findByRole('alert')).toHaveTextContent('Try again later')
  })

  it('filters the run history by status', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Status'), { target: { value: 'failed' } })

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith('/v1/automations/runs', { params: { page_size: 50, status: 'failed' } }),
    )
  })

  it('opens the steps of a run, hides them, and reports a failure to open one', async () => {
    await renderPage()

    fireEvent.click(screen.getAllByRole('button', { name: 'Show steps' })[0])
    expect(await screen.findByText('create_task · succeeded · Task t1 created')).toBeInTheDocument()
    expect(screen.getByText('send_sms · failed · carrier is down')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Hide steps' }))
    expect(screen.queryByText('create_task · succeeded · Task t1 created')).not.toBeInTheDocument()

    serve({ '/v1/automations/runs/run-2': () => apiError('Run not found') })
    fireEvent.click(screen.getAllByRole('button', { name: 'Show steps' })[1])
    expect(await screen.findByRole('alert')).toHaveTextContent('Run not found')
  })

  it('retries a failed run and shows the queued message', async () => {
    await renderPage()
    mockPost.mockResolvedValueOnce({ data: { ...runDetail, status: 'queued' } })

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByText(/The run is queued again/)).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/automations/runs/run-1/retry')
  })

  it('reports a refused retry with the server message', async () => {
    await renderPage()
    mockPost.mockImplementationOnce(() => apiError('Enable the rule before retrying its runs'))

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Enable the rule before retrying its runs')
  })

  it('reports a failed retry with the generic message when the error has no server detail', async () => {
    await renderPage()
    mockPost.mockImplementationOnce(() => Promise.reject(new Error('network down')))

    fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The run could not be retried.')
  })

  it('marks a notification as read and refreshes the list', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Mark as read' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/automations/notifications/n-1/read'))
    await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/v1/automations/notifications'))
  })

  it('reports a failed mark-as-read', async () => {
    await renderPage()
    mockPost.mockImplementationOnce(() => apiError('Notification not found'))

    fireEvent.click(screen.getByRole('button', { name: 'Mark as read' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Notification not found')
  })

  it('reports a failed run-history load', async () => {
    serve({ '/v1/automations/runs': () => apiError('History is unavailable') })
    render(<AutomationsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('History is unavailable')
  })

  it('keeps the builder working when the staff list cannot be read', async () => {
    serve({ '/v1/users': () => apiError('Forbidden') })
    render(<AutomationsPage />)
    await screen.findAllByText('Welcome')
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'notify_user' } })
    const recipient = screen.getByLabelText('Notify') as HTMLSelectElement
    expect(within(recipient).getAllByRole('option').map((option) => option.textContent)).toEqual([
      'The owner of the record',
    ])
  })

  it('saves a paused rule with a trimmed description, and drops an action before saving', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Paused rule' } })
    fireEvent.change(screen.getByLabelText('Description (optional)'), { target: { value: '  Greets leads  ' } })
    fireEvent.click(screen.getByLabelText('Turn this rule on'))
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.click(screen.getByRole('button', { name: 'Remove action 2' }))
    expect(screen.queryByLabelText('Action 2')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({
          description: 'Greets leads',
          is_active: false,
          actions: [{ type: 'send_sms', body: 'Hi' }],
        }),
      ),
    )
  })

  it('switches the record to update back to contact and resets the field to its first option', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'update_field' } })
    fireEvent.change(screen.getByLabelText('Record to update'), { target: { value: 'lead' } })
    expect(screen.getByLabelText('Field to set')).toHaveValue('status')
    fireEvent.change(screen.getByLabelText('Record to update'), { target: { value: 'contact' } })
    expect(screen.getByLabelText('Field to set')).toHaveValue('lead_status')
    expect(screen.getByLabelText('New value')).toHaveValue('new')
  })

  it('shows the email address for a staff member without a name', async () => {
    serve({
      '/v1/users': () =>
        Promise.resolve({
          data: [{ id: 'user-9', first_name: '', last_name: '', email: 'pat@example.com', is_active: true }],
        }),
    })
    render(<AutomationsPage />)
    await screen.findAllByText('Welcome')
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'notify_user' } })

    expect(screen.getByRole('option', { name: 'pat@example.com' })).toBeInTheDocument()
  })

  it('reports a failed save and keeps the builder on the rule being edited', async () => {
    await renderPage()

    fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
    mockPatch.mockImplementationOnce(() => Promise.reject(new Error('offline')))
    fireEvent.click(screen.getByRole('button', { name: 'Save rule' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The rule could not be saved.')
    expect(screen.getByText('Edit rule')).toBeInTheDocument()
  })

  it('says when there are no rules, runs or notifications, and shows no unread count when all are read', async () => {
    serve({
      '/v1/automations': () => Promise.resolve({ data: { total: 0, page: 1, page_size: 100, items: [] } }),
      '/v1/automations/runs': () => Promise.resolve({ data: { total: 0, page: 1, page_size: 50, items: [] } }),
      '/v1/automations/notifications': () => Promise.resolve({ data: { unread: 0, items: [] } }),
    })
    render(<AutomationsPage />)

    expect(await screen.findByText('No rules yet.')).toBeInTheDocument()
    expect(screen.getByText('No runs yet.')).toBeInTheDocument()
    expect(screen.getByText('No notifications.')).toBeInTheDocument()
    expect(screen.getByText('Notifications')).toBeInTheDocument()
  })

  it('shows a time that carries its own zone as given', async () => {
    serve({
      '/v1/automations': () =>
        Promise.resolve({
          data: { total: 1, page: 1, page_size: 100, items: [{ ...welcome, last_executed: '2026-12-04T08:00:00Z' }] },
        }),
    })
    render(<AutomationsPage />)
    await screen.findAllByText('Welcome')

    const lastRun = (await screen.findAllByText(/Last run/))[0]
    expect(lastRun.textContent).toContain(new Date('2026-12-04T08:00:00Z').toLocaleString())
  })

  it('offers every catalog operator when a condition has no field chosen yet', async () => {
    await renderPage()

    fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    fireEvent.change(screen.getByLabelText('Condition 1 field'), { target: { value: '' } })

    const operators = within(screen.getByLabelText('Condition 1 operator'))
      .getAllByRole('option')
      .map((option) => option.textContent)
    expect(operators).toEqual(['Choose an operator', ...catalog.operators])
  })

  it('stops adding conditions and actions at the workspace limits', async () => {
    await renderPage()

    for (let i = 0; i < catalog.max_conditions; i += 1) {
      fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    }
    expect(screen.getByRole('button', { name: 'Add condition' })).toBeDisabled()

    for (let i = 0; i < catalog.max_actions; i += 1) {
      fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    }
    expect(screen.getByRole('button', { name: 'Add action' })).toBeDisabled()
  })

  it('shows the trigger key for a rule whose trigger the catalog does not list', async () => {
    serve({
      '/v1/automations': () =>
        Promise.resolve({
          data: { total: 1, page: 1, page_size: 100, items: [{ ...welcome, trigger: 'ticket.created' }] },
        }),
    })
    render(<AutomationsPage />)

    expect(await screen.findByText('ticket.created')).toBeInTheDocument()
  })

  it('opens a rule whose trigger is no longer in the catalog for editing', async () => {
    serve({
      '/v1/automations': () =>
        Promise.resolve({
          data: { total: 1, page: 1, page_size: 100, items: [{ ...welcome, trigger: 'ticket.created' }] },
        }),
    })
    render(<AutomationsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Edit' }))
    expect(screen.getByText('Edit rule')).toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Add condition' }))
    expect(screen.getByLabelText('Condition 1 field')).toHaveValue('')
  })

  it('drops the owner assignment from a task when the trigger changes to one without an owner', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Call back' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'create_task' } })
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: 'Call back' } })
    fireEvent.click(screen.getByLabelText('Assign to the owner of the record'))
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'call.missed' } })

    expect(screen.queryByLabelText('Assign to the owner of the record')).not.toBeInTheDocument()
    fireEvent.click(screen.getByRole('button', { name: 'Create rule' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith(
        '/v1/automations',
        expect.objectContaining({
          trigger: 'call.missed',
          actions: [{ type: 'create_task', title: 'Call back', assign_to_owner: false }],
        }),
      ),
    )
  })

  it('switches a schedule back to daily and shows its time again', async () => {
    await renderPage()

    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'schedule.recurring' } })
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'hourly' } })
    expect(screen.queryByLabelText('Time (workspace time zone)')).not.toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('How often'), { target: { value: 'daily' } })

    expect(screen.getByLabelText('Time (workspace time zone)')).toHaveValue('09:00')
  })

  it('falls back to the action key and an empty field when the catalog does not describe them', async () => {
    const sparse = {
      ...catalog,
      actions: catalog.actions.filter((item) => item.key !== 'send_email'),
      update_fields: { contact: catalog.update_fields.contact },
    }
    serve({ '/v1/automations/catalog': () => Promise.resolve({ data: sparse }) })
    render(<AutomationsPage />)
    await screen.findAllByText('Welcome')

    fireEvent.click(screen.getByRole('button', { name: 'Add action' }))
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'send_email' } })
    expect(screen.getByRole('option', { name: 'send_email' })).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Action 1'), { target: { value: 'update_field' } })
    fireEvent.change(screen.getByLabelText('Record to update'), { target: { value: 'lead' } })

    expect(within(screen.getByLabelText('Field to set')).queryAllByRole('option')).toHaveLength(0)
    expect(within(screen.getByLabelText('New value')).queryAllByRole('option')).toHaveLength(0)
  })

  it('shows times stored as naive UTC in local time, and a dash when there is none', async () => {
    await renderPage()

    expect(screen.getAllByText(new Date('2026-12-04T08:00:00Z').toLocaleString()).length).toBeGreaterThan(0)
    expect(screen.getAllByText(/Last run —/).length).toBeGreaterThan(0)
    expect(screen.getByText(/Next run/)).toBeInTheDocument()
  })
})
