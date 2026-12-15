import { fireEvent, render, screen, waitFor } from '@testing-library/react'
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
      get: (...args: unknown[]) => (args[0] === '/v1/auth/me' ? Promise.resolve({ data: { role: 'tenant_owner' } }) : mockGet(...args)),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

const rejectWith = (detail: string) => Promise.reject({ response: { data: { detail } } })

const noteAutomation = {
  id: 'a1',
  name: 'Log calls',
  description: null,
  trigger: 'call_ended',
  action_type: 'add_note_to_contact',
  action_params: { body: 'Call logged' },
  is_active: true,
  executions: 3,
  last_executed: null,
}

const smsAutomation = {
  id: 'a2',
  name: 'Welcome text',
  description: 'Greets new contacts',
  trigger: 'contact_created',
  action_type: 'send_sms',
  action_params: { body: 'Welcome aboard' },
  is_active: false,
  executions: 0,
  last_executed: null,
}

const taskAutomation = {
  id: 'a3',
  name: 'Prep task',
  description: null,
  trigger: 'appointment_created',
  action_type: 'create_task',
  action_params: { title: 'Prepare file', due_in_hours: 4 },
  is_active: true,
  executions: 0,
  last_executed: null,
}

function listWith(...items: unknown[]) {
  return Promise.resolve({ data: { total: items.length, page: 1, page_size: 100, items } })
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  mockDelete.mockReset()
  mockGet.mockImplementation((url: string) => {
    if (url.endsWith('/runs')) return listWith()
    return listWith(noteAutomation, smsAutomation)
  })
})

describe('automations page', () => {
  it('shows a loading state, then the automations with their trigger and action', async () => {
    render(<AutomationsPage />)

    expect(screen.getByText('Loading automations...')).toBeInTheDocument()
    expect(await screen.findByText('Log calls')).toBeInTheDocument()
    expect(screen.getByText('Welcome text')).toBeInTheDocument()
    expect(screen.getByText('Call ended then Add a note to the contact')).toBeInTheDocument()
    expect(screen.getByText('Ran 3 times')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/automations', { params: { page_size: 100 } })
  })

  it('shows an empty state when there are no automations', async () => {
    mockGet.mockImplementation(() => listWith())
    render(<AutomationsPage />)

    expect(await screen.findByText('No automations yet. Create one above to start.')).toBeInTheDocument()
  })

  it('shows the server message when the list cannot be loaded', async () => {
    mockGet.mockImplementation(() => rejectWith('Your session has expired'))
    render(<AutomationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Your session has expired')
    expect(screen.queryByText('No automations yet. Create one above to start.')).not.toBeInTheDocument()
  })

  it('falls back to a generic load message when the error has no server detail', async () => {
    mockGet.mockImplementation(() => Promise.reject(new Error('offline')))
    render(<AutomationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('offline')
  })

  it('falls back to the generic message when a failed load has no detail at all', async () => {
    mockGet.mockImplementation(() => Promise.reject({ response: { data: {} } }))
    render(<AutomationsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Automations could not be loaded.')
  })

  it('creates an automation that sends a text, with the body it was given', async () => {
    mockPost.mockResolvedValue({ data: {} })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: '  Text on signup  ' } })
    fireEvent.change(screen.getByLabelText('Description'), { target: { value: 'Signup text' } })
    fireEvent.change(screen.getByLabelText('When'), { target: { value: 'lead_created' } })
    fireEvent.change(screen.getByLabelText('Do'), { target: { value: 'send_sms' } })
    fireEvent.change(screen.getByLabelText('Text message'), { target: { value: 'Hello there' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/automations', {
        name: 'Text on signup',
        description: 'Signup text',
        trigger: 'lead_created',
        action_type: 'send_sms',
        action_params: { body: 'Hello there' },
      })
    )
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
  })

  it('creates a task with a title and an optional due time', async () => {
    mockPost.mockResolvedValue({ data: {} })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Callback task' } })
    fireEvent.change(screen.getByLabelText('Do'), { target: { value: 'create_task' } })
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: 'Call back' } })
    fireEvent.change(screen.getByLabelText('Due in hours (optional)'), { target: { value: '6' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/automations', expect.objectContaining({
        name: 'Callback task',
        action_type: 'create_task',
        action_params: { title: 'Call back', due_in_hours: 6 },
        description: null,
      }))
    )
  })

  it('omits the due time when it is left empty', async () => {
    mockPost.mockResolvedValue({ data: {} })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Callback task' } })
    fireEvent.change(screen.getByLabelText('Do'), { target: { value: 'create_task' } })
    fireEvent.change(screen.getByLabelText('Task title'), { target: { value: 'Call back' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/automations', expect.objectContaining({
        action_params: { title: 'Call back' },
      }))
    )
  })

  it('shows the server refusal when a save is rejected', async () => {
    mockPost.mockImplementation(() => rejectWith('An automation with this name already exists'))
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Log calls' } })
    fireEvent.change(screen.getByLabelText('Note'), { target: { value: 'Dup' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    expect(await screen.findByText('An automation with this name already exists')).toBeInTheDocument()
  })

  it('shows the generic save message when the server gives no detail', async () => {
    mockPost.mockImplementation(() => Promise.reject({ response: {} }))
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'New' } })
    fireEvent.change(screen.getByLabelText('Note'), { target: { value: 'Body' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    expect(await screen.findByText('The automation could not be saved.')).toBeInTheDocument()
  })

  it('edits an automation, pre-filling the form and saving with PATCH', async () => {
    mockPatch.mockResolvedValue({ data: {} })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Edit Log calls' }))
    expect(screen.getByRole('heading', { name: 'Edit automation' })).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('Log calls')
    expect(screen.getByLabelText('Note')).toHaveValue('Call logged')

    fireEvent.change(screen.getByLabelText('Note'), { target: { value: 'Updated note' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save changes' }))

    await waitFor(() =>
      expect(mockPatch).toHaveBeenCalledWith('/v1/automations/a1', expect.objectContaining({
        name: 'Log calls',
        action_params: { body: 'Updated note' },
      }))
    )
  })

  it('pre-fills a task automation and a description when editing', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) return listWith()
      return listWith(taskAutomation, { ...smsAutomation, description: 'Greets new contacts' })
    })
    render(<AutomationsPage />)
    await screen.findByText('Prep task')

    fireEvent.click(screen.getByRole('button', { name: 'Edit Prep task' }))
    expect(screen.getByLabelText('Task title')).toHaveValue('Prepare file')
    expect(screen.getByLabelText('Due in hours (optional)')).toHaveValue(4)

    fireEvent.click(screen.getByRole('button', { name: 'Edit Welcome text' }))
    expect(screen.getByLabelText('Description')).toHaveValue('Greets new contacts')
    expect(screen.getByLabelText('Text message')).toHaveValue('Welcome aboard')
  })

  it('cancelling an edit clears the form back to a new automation', async () => {
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Edit Log calls' }))
    fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

    expect(screen.getByRole('heading', { name: 'New automation' })).toBeInTheDocument()
    expect(screen.getByLabelText('Name')).toHaveValue('')
  })

  it('switches an enabled automation off and reflects the server state', async () => {
    mockPost.mockResolvedValue({ data: { is_active: false } })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('switch', { name: 'Disable Log calls' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/automations/a1/disable'))
    expect(await screen.findByRole('switch', { name: 'Enable Log calls' })).toHaveAttribute('aria-checked', 'false')
  })

  it('switches a disabled automation on', async () => {
    mockPost.mockResolvedValue({ data: { is_active: true } })
    render(<AutomationsPage />)
    await screen.findByText('Welcome text')

    fireEvent.click(screen.getByRole('switch', { name: 'Enable Welcome text' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/automations/a2/enable'))
  })

  it('reports a failed switch without changing the row', async () => {
    mockPost.mockImplementation(() => rejectWith('Not enough permissions'))
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('switch', { name: 'Disable Log calls' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
    expect(screen.getByRole('switch', { name: 'Disable Log calls' })).toHaveAttribute('aria-checked', 'true')
  })

  it('asks for confirmation before deleting, and deletes when confirmed', async () => {
    mockDelete.mockResolvedValue({})
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Delete Log calls' }))
    expect(screen.getByText('Delete this automation?')).toBeInTheDocument()
    expect(mockDelete).not.toHaveBeenCalled()

    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))

    await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('/v1/automations/a1'))
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
  })

  it('keeps the automation when the delete is cancelled', async () => {
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Delete Log calls' }))
    fireEvent.click(screen.getByRole('button', { name: 'Keep it' }))

    expect(screen.queryByText('Delete this automation?')).not.toBeInTheDocument()
    expect(mockDelete).not.toHaveBeenCalled()
  })

  it('reports a failed delete', async () => {
    mockDelete.mockImplementation(() => rejectWith('Only owners and managers can delete automations'))
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Delete Log calls' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Only owners and managers can delete automations')
  })

  it('shows the run history of an automation with its successes and failures', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) {
        return listWith(
          { id: 'r1', status: 'success', error: null, entity_type: 'call', started_at: '2026-12-10T09:00:00' },
          { id: 'r2', status: 'failed', error: 'No consent is recorded', entity_type: 'contact', started_at: null }
        )
      }
      return listWith(noteAutomation)
    })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))

    expect(await screen.findByRole('heading', { name: 'Run history: Log calls' })).toBeInTheDocument()
    expect(screen.getByText('Succeeded')).toBeInTheDocument()
    expect(screen.getByText('Failed')).toBeInTheDocument()
    expect(screen.getByText('No consent is recorded')).toBeInTheDocument()
    expect(screen.getByText('call')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/automations/a1/runs', { params: { page_size: 20 } })
  })

  it('shows an empty run history for an automation that has not run', async () => {
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))

    expect(await screen.findByText('This automation has not run yet.')).toBeInTheDocument()
  })

  it('shows a loading state and then an error when the run history fails', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) return rejectWith('Automation not found')
      return listWith(noteAutomation)
    })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))

    expect(await screen.findByText('Automation not found')).toBeInTheDocument()
  })

  it('uses the generic message when the run history fails without detail', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) return Promise.reject(new Error(''))
      return listWith(noteAutomation)
    })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))

    expect(await screen.findByText('The run history could not be loaded.')).toBeInTheDocument()
  })

  it('shows a loading state while runs are fetched', async () => {
    let resolveRuns: (value: unknown) => void = () => undefined
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) return new Promise((resolve) => { resolveRuns = resolve })
      return listWith(noteAutomation)
    })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))
    expect(screen.getByText('Loading run history...')).toBeInTheDocument()

    resolveRuns({ data: { total: 0, page: 1, page_size: 20, items: [] } })
    expect(await screen.findByText('This automation has not run yet.')).toBeInTheDocument()
  })

  it('removes the run panel when its automation is deleted', async () => {
    mockDelete.mockResolvedValue({})
    mockGet.mockImplementation((url: string) => {
      if (url.endsWith('/runs')) return listWith()
      return listWith(noteAutomation)
    })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    fireEvent.click(screen.getByRole('button', { name: 'Run history for Log calls' }))
    await screen.findByText('This automation has not run yet.')
    mockGet.mockImplementation(() => listWith())
    fireEvent.click(screen.getByRole('button', { name: 'Delete Log calls' }))
    fireEvent.click(screen.getByRole('button', { name: 'Confirm delete' }))

    await waitFor(() => expect(screen.queryByRole('heading', { name: 'Run history: Log calls' })).not.toBeInTheDocument())
  })

  it('shows the list error when a refresh after a change fails', async () => {
    mockPost.mockResolvedValue({ data: {} })
    render(<AutomationsPage />)
    await screen.findByText('Log calls')

    mockGet.mockImplementation(() => rejectWith('Service unavailable'))
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'New' } })
    fireEvent.change(screen.getByLabelText('Note'), { target: { value: 'Body' } })
    fireEvent.click(screen.getByRole('button', { name: 'Create automation' }))

    expect(await screen.findByText('Service unavailable')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalled()
    expect(mockGet).toHaveBeenCalledTimes(2)
  })
})
