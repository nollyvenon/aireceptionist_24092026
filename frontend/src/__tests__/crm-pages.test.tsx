import { renderPage } from './test-utils'
import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import CompaniesPage from '@/app/dashboard/companies/page'
import LeadsPage from '@/app/dashboard/leads/page'
import PipelinePage from '@/app/dashboard/pipeline/page'
import TasksPage from '@/app/dashboard/tasks/page'
import CustomerPage from '@/app/dashboard/contacts/[id]/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()
let mockParams = { id: 'c1' }

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn() }),
  useParams: () => mockParams,
}))

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => (args[0] === '/v1/auth/me' ? Promise.resolve({ data: { role: 'tenant_owner' } }) : mockGet(...args)),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
    },
  }
})

const rejectWith = (detail: string) => Promise.reject({ response: { data: { detail } } })

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  mockParams = { id: 'c1' }
})

describe('companies page', () => {
  it('lists companies, searches them and adds a new one', async () => {
    mockGet.mockResolvedValue({ data: { items: [{ id: 'k1', name: 'Globex', industry: null, website: null }] } })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<CompaniesPage />)

    expect(await screen.findByText('Globex')).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Search companies'), { target: { value: 'glo' } })
    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith('/v1/companies', { params: { search: 'glo', page_size: 100 } })
    )

    fireEvent.change(screen.getByLabelText('Company name'), { target: { value: 'Initech' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save company' }))
    })
    expect(mockPost).toHaveBeenCalledWith('/v1/companies', { name: 'Initech' })
    expect(await screen.findByText('Added Initech.')).toBeInTheDocument()
  })

  it('shows the server reason when a company cannot be saved', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockImplementation(() => rejectWith('Not enough permissions'))
    await renderPage(<CompaniesPage />)

    fireEvent.change(screen.getByLabelText('Company name'), { target: { value: 'Initech' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save company' }))
    })

    expect(await screen.findByText('Not enough permissions')).toBeInTheDocument()
  })

  it('reports a failed load', async () => {
    mockGet.mockImplementation(() => rejectWith('Server is busy'))
    await renderPage(<CompaniesPage />)

    expect(await screen.findByText('Server is busy')).toBeInTheDocument()
  })
})

describe('leads page', () => {
  const lead = {
    id: 'l1',
    first_name: 'Ada',
    last_name: 'Lovelace',
    email: 'ada@example.com',
    company_name: 'Analytical',
    status: 'new',
    effective_score: 55,
    score_factors: [{ rule: 'Has an email address', points: 30 }],
    contact_id: null,
  }

  it('shows the score and why it was given, and changes status', async () => {
    mockGet.mockResolvedValue({ data: { items: [lead] } })
    mockPatch.mockResolvedValue({ data: {} })
    await renderPage(<LeadsPage />)

    expect(await screen.findByText('Score 55')).toBeInTheDocument()
    expect(screen.getByText(/Has an email address \(\+30\)/)).toBeInTheDocument()
    fireEvent.change(screen.getByLabelText('Status for Ada'), { target: { value: 'qualified' } })
    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/leads/l1', { status: 'qualified' }))
  })

  it('creates a lead without blank optional fields', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<LeadsPage />)

    fireEvent.change(screen.getByLabelText('First name'), { target: { value: 'Grace' } })
    fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'grace@example.com' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save lead' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/leads', { first_name: 'Grace', email: 'grace@example.com' })
    expect(await screen.findByText('Lead saved and scored.')).toBeInTheDocument()
  })

  it('converts a lead into a contact and marks it converted', async () => {
    mockGet.mockResolvedValue({ data: { items: [lead] } })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<LeadsPage />)

    await screen.findByText('Score 55')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Convert' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/leads/l1/convert')
    expect(await screen.findByText('Lead converted into a contact.')).toBeInTheDocument()
  })

  it('reports a refused status change', async () => {
    mockGet.mockResolvedValue({ data: { items: [lead] } })
    mockPatch.mockImplementation(() => rejectWith('A converted lead keeps its status'))
    await renderPage(<LeadsPage />)

    await screen.findByText('Score 55')
    fireEvent.change(screen.getByLabelText('Status for Ada'), { target: { value: 'junk' } })

    expect(await screen.findByText('A converted lead keeps its status')).toBeInTheDocument()
  })

  it('shows an empty state', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    await renderPage(<LeadsPage />)

    expect(await screen.findByText('No leads yet')).toBeInTheDocument()
  })
})

describe('pipeline page', () => {
  const pipeline = {
    id: 'p1',
    name: 'Sales',
    stages: [
      { key: 'new', name: 'New', probability: 10 },
      { key: 'proposal', name: 'Proposal', probability: 50 },
    ],
  }
  const deal = { id: 'd1', title: 'Pro plan', stage_key: 'new', amount: '300.00', currency: 'USD', status: 'open', probability: 10 }
  const forecast = {
    currency: 'USD',
    open_deals: 1,
    open_amount: '300.00',
    weighted_open_amount: '30.00',
    won_amount: '0.00',
    lost_amount: '0.00',
    win_rate_percent: null,
  }

  const serve = (pipelines: unknown[], deals: unknown[] = [deal]) => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/pipelines') return Promise.resolve({ data: pipelines })
      if (url === '/v1/deals') return Promise.resolve({ data: { items: deals } })
      if (url === '/v1/deals/forecast') return Promise.resolve({ data: forecast })
      return Promise.reject(new Error(`unexpected ${url}`))
    })
  }

  it('shows the forecast and the deals in their stages', async () => {
    serve([pipeline])
    await renderPage(<PipelinePage />)

    expect(await screen.findByText('Pro plan')).toBeInTheDocument()
    expect(screen.getByText('Forecast (USD)')).toBeInTheDocument()
    expect(screen.getByText('300.00 USD')).toBeInTheDocument()
    expect(screen.getByText('—')).toBeInTheDocument()
    expect(screen.getByRole('region', { name: 'Stage New' })).toContainElement(screen.getByText('Pro plan'))
  })

  it('creates a default pipeline when the workspace has none', async () => {
    mockGet.mockImplementation((url: string) =>
      Promise.resolve({ data: url === '/v1/pipelines' ? [] : { items: [], currency: 'USD' } })
    )
    mockPost.mockResolvedValue({ data: pipeline })
    await renderPage(<PipelinePage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Create sales pipeline' }))

    expect(await screen.findByText('Add a deal')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/pipelines', { name: 'Sales' })
  })

  it('adds a deal with an optional amount', async () => {
    serve([pipeline], [])
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<PipelinePage />)

    await screen.findByText('Forecast (USD)')
    fireEvent.change(screen.getByLabelText('Deal name'), { target: { value: 'Starter' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Add deal' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/deals', { pipeline_id: 'p1', title: 'Starter' })
    expect(await screen.findByText('Deal added.')).toBeInTheDocument()
  })

  it('moves a deal to another stage', async () => {
    serve([pipeline])
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<PipelinePage />)

    await screen.findByText('Pro plan')
    fireEvent.change(screen.getByLabelText('Move Pro plan'), { target: { value: 'proposal' } })

    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/deals/d1/stage', { stage_key: 'proposal' }))
  })

  it('marks a deal won', async () => {
    serve([pipeline])
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<PipelinePage />)

    await screen.findByText('Pro plan')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Won' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/deals/d1/won')
  })

  it('asks for a reason before marking a deal lost, and does nothing when no reason is given', async () => {
    serve([pipeline])
    mockPost.mockResolvedValue({ data: {} })
    const prompt = jest.spyOn(window, 'prompt').mockReturnValueOnce('   ').mockReturnValueOnce('Budget')
    await renderPage(<PipelinePage />)

    await screen.findByText('Pro plan')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Lost' }))
    })
    expect(mockPost).not.toHaveBeenCalled()

    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Lost' }))
    })
    expect(mockPost).toHaveBeenCalledWith('/v1/deals/d1/lost', { reason: 'Budget' })
    prompt.mockRestore()
  })

  it('reports a forecast that mixes currencies', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/pipelines') return Promise.resolve({ data: [pipeline] })
      if (url === '/v1/deals') return Promise.resolve({ data: { items: [] } })
      return rejectWith('This pipeline has deals in several currencies (EUR, USD). Pass ?currency=')
    })
    await renderPage(<PipelinePage />)

    expect(await screen.findByText(/several currencies/)).toBeInTheDocument()
  })
})

describe('tasks page', () => {
  it('lists open tasks and completes one', async () => {
    mockGet.mockResolvedValue({
      data: { items: [{ id: 't1', title: 'Send proposal', due_at: null, status: 'open' }] },
    })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<TasksPage />)

    expect(await screen.findByText('Send proposal')).toBeInTheDocument()
    expect(screen.getByText('No due date')).toBeInTheDocument()
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Complete' }))
    })
    expect(mockPost).toHaveBeenCalledWith('/v1/tasks/t1/complete')
  })

  it('creates a task with a due time converted to an ISO timestamp', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<TasksPage />)

    await screen.findByText('No open tasks')
    fireEvent.change(screen.getByLabelText('Task'), { target: { value: 'Call back' } })
    fireEvent.change(screen.getByLabelText('Due'), { target: { value: '2027-04-10T09:30' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Add task' }))
    })

    const body = mockPost.mock.calls[0][1]
    expect(body.title).toBe('Call back')
    expect(new Date(body.due_at).toISOString()).toBe(body.due_at)
  })

  it('reports a failed completion', async () => {
    mockGet.mockResolvedValue({ data: { items: [{ id: 't1', title: 'Send', due_at: '2027-01-01T10:00:00', status: 'open' }] } })
    mockPost.mockImplementation(() => rejectWith('Task is already complete'))
    await renderPage(<TasksPage />)

    await screen.findByText('Send')
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Complete' }))
    })

    expect(await screen.findByText('Task is already complete')).toBeInTheDocument()
  })
})

describe('customer page', () => {
  const view = {
    contact: { first_name: 'Ada', last_name: 'Lovelace', email: 'ada@example.com', phone: null, lead_status: 'qualified', is_active: true },
    company: { id: 'k1', name: 'Analytical' },
    deals: [{ id: 'd1', title: 'Pro plan', stage_key: 'new', status: 'open', amount: '300.00', currency: 'USD' }],
    open_tasks: [{ id: 't1', title: 'Send proposal', due_at: null }],
    activities: [{ id: 'a1', kind: 'note', subject: null, body: 'Interested in SSO', created_at: null }],
    appointments: [{ id: 'ap1', title: 'Demo', start_time: '2027-02-01T10:00:00', status: 'scheduled' }],
    calls: [{ id: 'c1', direction: 'inbound', status: 'completed', summary: 'Asked about pricing', started_at: null }],
  }

  it('shows the whole relationship for one contact', async () => {
    mockGet.mockResolvedValue({ data: view })
    await renderPage(<CustomerPage />)

    expect(await screen.findByRole('heading', { name: 'Ada Lovelace' })).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/contacts/c1/360')
    expect(screen.getByText('Company: Analytical')).toBeInTheDocument()
    expect(screen.getByText('Pro plan · new · open · 300.00 USD')).toBeInTheDocument()
    expect(screen.getByText('Send proposal')).toBeInTheDocument()
    expect(screen.getByText('Interested in SSO')).toBeInTheDocument()
    expect(screen.getByText(/Asked about pricing/)).toBeInTheDocument()
  })

  it('saves a note against the contact and reloads the timeline', async () => {
    mockGet.mockResolvedValue({ data: view })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<CustomerPage />)

    await screen.findByRole('heading', { name: 'Ada Lovelace' })
    fireEvent.change(screen.getByLabelText('Add a note'), { target: { value: 'Asked for a quote' } })
    await act(async () => {
      fireEvent.click(screen.getByRole('button', { name: 'Save note' }))
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/activities', { kind: 'note', body: 'Asked for a quote', contact_id: 'c1' })
    await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(2))
  })

  it('explains when the customer cannot be loaded', async () => {
    mockGet.mockImplementation(() => rejectWith('Not found'))
    await renderPage(<CustomerPage />)

    expect(await screen.findByText('Not found')).toBeInTheDocument()
  })

  it('shows empty states for a contact with no history', async () => {
    mockGet.mockResolvedValue({
      data: { ...view, company: null, deals: [], open_tasks: [], activities: [], appointments: [], calls: [] },
    })
    await renderPage(<CustomerPage />)

    expect(await screen.findByText('No deals')).toBeInTheDocument()
    expect(screen.getByText('Nothing recorded yet')).toBeInTheDocument()
    expect(screen.getByText('No calls')).toBeInTheDocument()
    expect(screen.getByText('Company: —')).toBeInTheDocument()
  })

  it('falls back to a loading message while the request is pending', async () => {
    mockGet.mockReturnValue(new Promise(() => {}))
    await renderPage(<CustomerPage />)

    expect(screen.getByText('Loading customer...')).toBeInTheDocument()
  })
})
