import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import { CopilotPanel } from '@/components/copilot/copilot-panel'
import { NextActionsPanel } from '@/components/copilot/next-actions-panel'
import { CallSummaryPanel } from '@/components/copilot/call-summary-panel'
import { ReplyDraftPanel } from '@/components/copilot/reply-draft-panel'
import LeadsPage from '@/app/dashboard/leads/page'
import PipelinePage from '@/app/dashboard/pipeline/page'
import CallsPage from '@/app/dashboard/calls/page'
import InboxPage from '@/app/dashboard/inbox/page'
import { requestCallSummary, requestNextActions, requestReplyDraft } from '@/lib/copilot'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()

jest.mock('next/navigation', () => ({
  useRouter: () => ({ push: jest.fn(), replace: jest.fn() }),
  useParams: () => ({}),
}))

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
    },
  }
})

const rejectWith = (detail?: string) =>
  Promise.reject(detail === undefined ? new Error('network down') : { response: { data: { detail } } })

const suggestions = {
  suggestions: [
    { title: 'Email Ada the quote', rationale: 'Asked by email.', channel: 'email' },
    { title: 'Call back', rationale: 'Number confirmed.', channel: 'call' },
    { title: 'Log a task', rationale: 'Follow up.', channel: 'task' },
    { title: 'Check the file', rationale: 'Nothing channel bound.', channel: 'none' },
    { title: 'Text the link', rationale: 'Quick check.', channel: 'sms' },
  ],
  note: 'Written by AI from this record.',
}

const lead = {
  id: 'l1',
  first_name: 'Ada',
  last_name: 'Lovelace',
  email: null,
  company_name: null,
  status: 'new',
  effective_score: 40,
  score_factors: [],
  contact_id: null,
}

const deal = {
  id: 'd1',
  title: 'Website rebuild',
  stage_key: 'proposal',
  amount: '2500.00',
  currency: 'GBP',
  status: 'open',
  probability: 60,
}

const pipelineList = [
  {
    id: 'p1',
    name: 'Sales',
    stages: [
      { key: 'qualify', name: 'Qualify', probability: 20 },
      { key: 'proposal', name: 'Proposal', probability: 60 },
    ],
  },
]

const forecast = {
  currency: 'GBP',
  open_deals: 1,
  open_amount: '2500.00',
  weighted_open_amount: '1500.00',
  won_amount: '0',
  lost_amount: '0',
  win_rate_percent: null,
}

const call = {
  id: 'c1',
  from_number: '+447700900123',
  to_number: '+442079460000',
  status: 'completed',
  duration_seconds: 95,
  started_at: '2026-12-01T10:00:00Z',
}

const conversation = {
  id: 'cv1',
  contact_id: 'ct1',
  contact_name: 'Ada Lovelace',
  channel: 'sms',
  status: 'open',
  priority: 'normal',
  unread_count: 0,
  last_message_at: null,
}

const thread = {
  ...conversation,
  messages: [
    { id: 'm1', direction: 'inbound', channel: 'sms', status: 'received', body: 'Any openings?', error: null, created_at: null },
  ],
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  process.env.NEXT_PUBLIC_FEATURE_COPILOT = 'true'
})

afterEach(() => {
  delete process.env.NEXT_PUBLIC_FEATURE_COPILOT
})

describe('CopilotPanel', () => {
  it('shows a working state, then the result', async () => {
    let finish: (value: string) => void = () => undefined
    const run = jest.fn(() => new Promise<string>((resolve) => (finish = resolve)))
    render(
      <CopilotPanel<string>
        title="Panel"
        description="Description"
        actionLabel="Run it"
        failureMessage="Failed."
        run={run}
        render={(value) => <p>Result: {value}</p>}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Run it' }))
    expect(screen.getByRole('button', { name: 'Working…' })).toBeDisabled()

    await act(async () => finish('done'))
    expect(await screen.findByText('Result: done')).toBeInTheDocument()
    expect(run).toHaveBeenCalledTimes(1)
  })

  it('shows the server reason when a request is refused', async () => {
    const run = jest.fn(() => rejectWith('The copilot daily limit of 1 calls has been reached.'))
    render(
      <CopilotPanel<string>
        title="Panel"
        description="Description"
        actionLabel="Run it"
        failureMessage="Failed."
        run={run}
        render={() => null}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Run it' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The copilot daily limit of 1 calls has been reached.')
    expect(screen.getByRole('button', { name: 'Run it' })).not.toBeDisabled()
  })

  it('falls back to its own message when no reason comes back', async () => {
    render(
      <CopilotPanel<string>
        title="Panel"
        description="Description"
        actionLabel="Run it"
        failureMessage="Could not run."
        run={() => Promise.reject({ response: { status: 500, data: {} } })}
        render={() => null}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Run it' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not run.')
  })

  it('reports a network failure with its own readable message', async () => {
    render(
      <CopilotPanel<string>
        title="Panel"
        description="Description"
        actionLabel="Run it"
        failureMessage="Could not run."
        run={() => rejectWith(undefined)}
        render={() => null}
      />,
    )

    fireEvent.click(screen.getByRole('button', { name: 'Run it' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('network down')
  })
})

describe('copilot requests', () => {
  it('post to the copilot routes and return the body', async () => {
    mockPost.mockResolvedValue({ data: { ok: true } })

    await expect(requestNextActions('leads', 'l1')).resolves.toEqual({ ok: true })
    await expect(requestNextActions('deals', 'd1')).resolves.toEqual({ ok: true })
    await expect(requestCallSummary('c1')).resolves.toEqual({ ok: true })
    await expect(requestReplyDraft('cv1')).resolves.toEqual({ ok: true })
    await expect(requestReplyDraft('cv1', '  offer Friday  ')).resolves.toEqual({ ok: true })

    expect(mockPost.mock.calls).toEqual([
      ['/v1/copilot/leads/l1/next-actions'],
      ['/v1/copilot/deals/d1/next-actions'],
      ['/v1/copilot/calls/c1/summary'],
      ['/v1/copilot/conversations/cv1/reply-draft', undefined],
      ['/v1/copilot/conversations/cv1/reply-draft', { instruction: 'offer Friday' }],
    ])
  })
})

describe('NextActionsPanel', () => {
  it('lists each suggestion with its channel, rationale and the AI note', async () => {
    mockPost.mockResolvedValue({ data: suggestions })
    render(<NextActionsPanel kind="leads" id="l1" />)

    fireEvent.click(screen.getByRole('button', { name: 'Suggest next steps' }))

    expect(await screen.findByText('Email Ada the quote')).toBeInTheDocument()
    expect(screen.getByText('Asked by email.')).toBeInTheDocument()
    expect(screen.getByText('Email')).toBeInTheDocument()
    expect(screen.getByText('Call')).toBeInTheDocument()
    expect(screen.getByText('Task')).toBeInTheDocument()
    expect(screen.getByText('No channel')).toBeInTheDocument()
    expect(screen.getByText('Text message')).toBeInTheDocument()
    expect(screen.getByText('Written by AI from this record.')).toBeInTheDocument()
  })

  it('says so when there is nothing to suggest', async () => {
    mockPost.mockResolvedValue({ data: { suggestions: [], note: 'Note.' } })
    render(<NextActionsPanel kind="deals" id="d1" />)

    fireEvent.click(screen.getByRole('button', { name: 'Suggest next steps' }))

    expect(await screen.findByText('No suggestions for this record.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/deals/d1/next-actions')
  })
})

describe('CallSummaryPanel', () => {
  it('shows the summary for the call', async () => {
    mockPost.mockResolvedValue({ data: { summary: 'The caller wants a visit.', note: 'Check it.' } })
    render(<CallSummaryPanel callId="c1" />)

    fireEvent.click(screen.getByRole('button', { name: 'Summarize call' }))

    expect(await screen.findByText('The caller wants a visit.')).toBeInTheDocument()
    expect(screen.getByText('Check it.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/calls/c1/summary')
  })

  it('shows the reason when the call has no transcript', async () => {
    mockPost.mockReturnValue(rejectWith('This call has no transcript to summarize.'))
    render(<CallSummaryPanel callId="c1" />)

    fireEvent.click(screen.getByRole('button', { name: 'Summarize call' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('This call has no transcript to summarize.')
  })
})

describe('ReplyDraftPanel', () => {
  it('sends the staff instruction and hands the chosen draft back', async () => {
    mockPost.mockResolvedValue({
      data: { channel: 'email', subject: 'Your visit', body: 'Friday at 10 works.', note: 'Review it.' },
    })
    const onUse = jest.fn()
    render(<ReplyDraftPanel conversationId="cv1" onUse={onUse} />)

    fireEvent.change(screen.getByLabelText('Instruction for the draft (optional)'), {
      target: { value: 'offer Friday 10am' },
    })
    fireEvent.click(screen.getByRole('button', { name: 'Draft a reply' }))

    expect(await screen.findByText('Friday at 10 works.')).toBeInTheDocument()
    expect(screen.getByText('Your visit')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/conversations/cv1/reply-draft', { instruction: 'offer Friday 10am' })

    fireEvent.click(screen.getByRole('button', { name: 'Use this draft' }))
    expect(onUse).toHaveBeenCalledWith({
      channel: 'email',
      subject: 'Your visit',
      body: 'Friday at 10 works.',
      note: 'Review it.',
    })
  })

  it('omits the subject for a text message draft', async () => {
    mockPost.mockResolvedValue({ data: { channel: 'sms', subject: '', body: 'See you Friday.', note: 'n' } })
    render(<ReplyDraftPanel conversationId="cv1" onUse={jest.fn()} />)

    fireEvent.click(screen.getByRole('button', { name: 'Draft a reply' }))

    expect(await screen.findByText('See you Friday.')).toBeInTheDocument()
    expect(screen.queryByText('Subject:')).not.toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/conversations/cv1/reply-draft', undefined)
  })
})

describe('copilot embeds on the dashboard pages', () => {
  it('leads: opens the next-steps panel for the chosen lead', async () => {
    mockGet.mockResolvedValue({ data: { items: [lead] } })
    mockPost.mockResolvedValue({ data: suggestions })
    render(<LeadsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Suggest next steps for Ada' }))
    fireEvent.click(screen.getByRole('button', { name: 'Suggest next steps' }))

    expect(await screen.findByText('Email Ada the quote')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/leads/l1/next-actions')
  })

  it('leads: hides the copilot while its flag is off', async () => {
    delete process.env.NEXT_PUBLIC_FEATURE_COPILOT
    mockGet.mockResolvedValue({ data: { items: [lead] } })
    render(<LeadsPage />)

    expect(await screen.findByText('Ada Lovelace', { exact: false })).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Suggest next steps for Ada' })).not.toBeInTheDocument()
  })

  it('pipeline: opens the next-steps panel for a deal', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/pipelines') return Promise.resolve({ data: pipelineList })
      if (url === '/v1/deals/forecast') return Promise.resolve({ data: forecast })
      return Promise.resolve({ data: { items: [deal] } })
    })
    mockPost.mockResolvedValue({ data: suggestions })
    render(<PipelinePage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Suggest next steps for Website rebuild' }))
    fireEvent.click(screen.getByRole('button', { name: 'Suggest next steps' }))

    expect(await screen.findByText('Call back')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/deals/d1/next-actions')
  })

  it('calls: summarizes the call that was opened', async () => {
    mockGet.mockResolvedValue({ data: { items: [call] } })
    mockPost.mockResolvedValue({ data: { summary: 'Visit booked.', note: 'n' } })
    render(<CallsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'View' }))
    fireEvent.click(screen.getByRole('button', { name: 'Summarize call' }))

    expect(await screen.findByText('Visit booked.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/copilot/calls/c1/summary')
  })

  it('inbox: a draft replaces the reply text when it is used', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/conversations') return Promise.resolve({ data: { items: [conversation] } })
      return Promise.resolve({ data: thread })
    })
    mockPost.mockImplementation((url: string) => {
      if (url === '/v1/conversations/cv1/read') return Promise.resolve({ data: {} })
      return Promise.resolve({ data: { channel: 'sms', subject: '', body: 'Friday works.', note: 'n' } })
    })
    render(<InboxPage />)

    fireEvent.click(await screen.findByText('Ada Lovelace'))
    fireEvent.click(await screen.findByRole('button', { name: 'Draft a reply' }))
    fireEvent.click(await screen.findByRole('button', { name: 'Use this draft' }))

    await waitFor(() => expect(screen.getByLabelText('Reply')).toHaveValue('Friday works.'))
  })

  it('inbox: the draft panel stays hidden while the flag is off', async () => {
    delete process.env.NEXT_PUBLIC_FEATURE_COPILOT
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/conversations') return Promise.resolve({ data: { items: [conversation] } })
      return Promise.resolve({ data: thread })
    })
    mockPost.mockResolvedValue({ data: {} })
    render(<InboxPage />)

    fireEvent.click(await screen.findByText('Ada Lovelace'))
    expect(await screen.findByText('Any openings?')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Draft a reply' })).not.toBeInTheDocument()
  })
})
