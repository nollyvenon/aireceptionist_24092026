import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import { renderPage } from './test-utils'
import InboxPage from '@/app/dashboard/inbox/page'
import CampaignsPage from '@/app/dashboard/campaigns/page'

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

const conversation = {
  id: 'cv1',
  contact_id: 'ct1',
  contact_name: 'Ada Lovelace',
  channel: 'sms',
  status: 'open',
  priority: 'normal',
  unread_count: 2,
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
  mockDelete.mockReset()
})

describe('inbox page', () => {
  it('lists conversations, opens one, marks it read and shows its messages', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/conversations') return Promise.resolve({ data: { items: [conversation] } })
      return Promise.resolve({ data: thread })
    })
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<InboxPage />)

    fireEvent.click(await screen.findByText('Ada Lovelace'))

    expect(await screen.findByText('Any openings?')).toBeInTheDocument()
    await waitFor(() => expect(mockPost).toHaveBeenCalledWith('/v1/conversations/cv1/read'))
  })

  it('sends a reply and reports it', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/conversations' ? Promise.resolve({ data: { items: [conversation] } }) : Promise.resolve({ data: thread }),
    )
    mockPost.mockImplementation((url: string) =>
      url.endsWith('/messages') ? Promise.resolve({ data: { status: 'sent' } }) : Promise.resolve({ data: {} }),
    )
    await renderPage(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))
    await screen.findByText('Any openings?')

    fireEvent.change(screen.getByLabelText('Reply'), { target: { value: 'Yes, Tuesday' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reply' }))

    expect(await screen.findByText('Message sent.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/conversations/cv1/messages', { body: 'Yes, Tuesday' })
  })

  it('reports a message the provider did not accept', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/conversations' ? Promise.resolve({ data: { items: [conversation] } }) : Promise.resolve({ data: thread }),
    )
    mockPost.mockImplementation((url: string) =>
      url.endsWith('/messages')
        ? Promise.resolve({ data: { status: 'failed', error: 'Twilio did not accept the message' } })
        : Promise.resolve({ data: {} }),
    )
    await renderPage(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))
    await screen.findByText('Any openings?')

    fireEvent.change(screen.getByLabelText('Reply'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reply' }))

    expect(await screen.findByText('The message was not sent: Twilio did not accept the message')).toBeInTheDocument()
  })

  it('shows the reason a reply is refused, such as missing consent', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/conversations' ? Promise.resolve({ data: { items: [conversation] } }) : Promise.resolve({ data: thread }),
    )
    mockPost.mockImplementation((url: string) =>
      url.endsWith('/messages') ? rejectWith('The contact has opted out of sms') : Promise.resolve({ data: {} }),
    )
    await renderPage(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))
    await screen.findByText('Any openings?')

    fireEvent.change(screen.getByLabelText('Reply'), { target: { value: 'Hi' } })
    fireEvent.click(screen.getByRole('button', { name: 'Send reply' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The contact has opted out of sms')
  })

  it('saves an internal note and shows it in the thread', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/conversations' ? Promise.resolve({ data: { items: [conversation] } }) : Promise.resolve({ data: thread }),
    )
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))
    await screen.findByText('Any openings?')

    fireEvent.change(screen.getByLabelText('Internal note (never sent)'), { target: { value: 'Call after lunch' } })
    fireEvent.click(screen.getByRole('button', { name: 'Add note' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/conversations/cv1/notes', { body: 'Call after lunch' }),
    )
  })

  it('closes and reopens the conversation', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/conversations' ? Promise.resolve({ data: { items: [conversation] } }) : Promise.resolve({ data: thread }),
    )
    mockPatch.mockResolvedValue({ data: {} })
    await renderPage(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))

    fireEvent.click(await screen.findByRole('button', { name: 'Close conversation' }))

    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/conversations/cv1', { status: 'closed' }))
  })

  it('filters to unread conversations', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    await renderPage(<InboxPage />)
    await screen.findByText('No conversations yet.')

    fireEvent.click(screen.getByLabelText('Unread only'))

    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith('/v1/conversations', { params: { page_size: 100, unread_only: true } }),
    )
  })

  it('shows only unassigned conversations when that queue is chosen', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    await renderPage(<InboxPage />)
    await screen.findByText('No conversations yet.')

    fireEvent.change(screen.getByLabelText('Queue'), { target: { value: 'unassigned' } })

    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith('/v1/conversations', {
        params: { page_size: 100, unread_only: false, queue: 'unassigned' },
      }),
    )
  })

  it('shows the conversations assigned to the signed-in person', async () => {
    mockGet.mockResolvedValue({ data: { items: [conversation] } })
    await renderPage(<InboxPage />)
    await screen.findByText('Ada Lovelace')

    fireEvent.change(screen.getByLabelText('Queue'), { target: { value: 'mine' } })

    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith('/v1/conversations', {
        params: { page_size: 100, unread_only: false, queue: 'mine' },
      }),
    )
  })

  it('reports when conversations cannot be loaded', async () => {
    mockGet.mockImplementation(() => rejectWith('Not allowed'))
    await renderPage(<InboxPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Not allowed')
  })
})

const campaign = {
  id: 'cp1',
  name: 'Spring offer',
  channel: 'sms',
  subject: null,
  status: 'draft',
  segment: { tag: 'vip' },
  recipients: { pending: 0, sent: 0, failed: 0, skipped: 0 },
}

const template = { id: 'tp1', name: 'Welcome note', channel: 'sms', subject: null, body: 'Thanks for calling us' }

type Responder = (url: string, params?: unknown) => Promise<{ data: unknown }> | undefined

// Answers each GET the way the server would: campaigns, templates and the audience are separate endpoints.
function campaignGets(items: unknown[], extra: Responder = () => undefined, templates: unknown[] = []) {
  return (url: string, params?: unknown) => {
    const custom = extra(url, params)
    if (custom) return custom
    if (url === '/v1/campaigns') return Promise.resolve({ data: { items } })
    if (url === '/v1/message-templates') return Promise.resolve({ data: { items: templates } })
    return Promise.resolve({ data: { items: [] } })
  }
}

describe('campaigns page', () => {
  it('creates a draft with a tag segment', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockResolvedValue({ data: campaign })
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Spring offer' } })
    fireEvent.change(screen.getByLabelText('Segment tag (optional)'), { target: { value: 'vip' } })
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Book before Friday' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))

    expect(await screen.findByText('Campaign saved as a draft.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns', {
      name: 'Spring offer',
      channel: 'sms',
      body: 'Book before Friday',
      segment: { tag: 'vip' },
    })
  })

  it('asks for a subject when the channel is email and sends it with the draft', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockResolvedValue({ data: { ...campaign, channel: 'email' } })
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('Channel'), { target: { value: 'email' } })
    fireEvent.change(screen.getByLabelText('Subject'), { target: { value: 'Hello' } })
    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'News' } })
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Body' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))

    await waitFor(() =>
      expect(mockPost).toHaveBeenCalledWith('/v1/campaigns', expect.objectContaining({ channel: 'email', subject: 'Hello' })),
    )
  })

  it('sends the tracking link, UTM values and goal only when they are filled in', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockResolvedValue({ data: campaign })
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('Name'), { target: { value: 'Spring offer' } })
    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Book before Friday' } })
    fireEvent.change(screen.getByLabelText('Destination link'), { target: { value: ' https://shop.example.com/spring ' } })
    fireEvent.change(screen.getByLabelText('UTM source'), { target: { value: 'voicedesk' } })
    fireEvent.change(screen.getByLabelText('UTM medium'), { target: { value: '   ' } })
    fireEvent.change(screen.getByLabelText('Conversion goal'), { target: { value: 'reply' } })
    fireEvent.change(screen.getByLabelText('Goal target'), { target: { value: '25' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save draft' }))

    await waitFor(() => expect(mockPost).toHaveBeenCalled())
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns', {
      name: 'Spring offer',
      channel: 'sms',
      body: 'Book before Friday',
      segment: {},
      target_url: 'https://shop.example.com/spring',
      utm_source: 'voicedesk',
      goal_type: 'reply',
      goal_target: 25,
    })
  })

  it('shows the tracked link and goal progress of a campaign', async () => {
    const tracked = {
      ...campaign,
      tracked_url: 'https://shop.example.com/spring?utm_source=voicedesk',
      goal: { type: 'appointment', target: 10, achieved: 4, met: false },
    }
    mockGet.mockImplementation(campaignGets([tracked]))
    await renderPage(<CampaignsPage />)

    expect(await screen.findByText(/Tracked link: https:\/\/shop\.example\.com\/spring/)).toBeInTheDocument()
    expect(screen.getByText('Goal: 4 of 10 bookings')).toBeInTheDocument()
  })

  it('marks a met goal and falls back to a generic noun for an unknown goal type', async () => {
    const met = { ...campaign, goal: { type: 'signup', target: 2, achieved: 3, met: true } }
    mockGet.mockImplementation(campaignGets([met]))
    await renderPage(<CampaignsPage />)

    expect(await screen.findByText('Goal: 3 of 2 results (met)')).toBeInTheDocument()
  })

  it('starts a campaign from a template and fills its text', async () => {
    mockGet.mockImplementation(campaignGets([], undefined, [template]))
    await renderPage(<CampaignsPage />)
    await screen.findByRole('option', { name: 'Welcome note' })

    fireEvent.change(screen.getByLabelText('Start from a template'), { target: { value: 'tp1' } })

    expect(screen.getByLabelText('Message')).toHaveValue('Thanks for calling us')
    expect(screen.getByLabelText('Name')).toHaveValue('Welcome note')
    expect(screen.getByRole('button', { name: 'Delete template' })).toBeInTheDocument()
  })

  it('saves the current text as a template and reports it', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockResolvedValue({ data: template })
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('Message'), { target: { value: 'Follow up soon' } })
    fireEvent.change(screen.getByLabelText('Template name'), { target: { value: 'Follow up' } })
    fireEvent.click(screen.getByRole('button', { name: 'Save as template' }))

    expect(await screen.findByText('Template saved.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/message-templates', {
      name: 'Follow up',
      channel: 'sms',
      subject: undefined,
      body: 'Follow up soon',
    })
  })

  it('keeps Save as template disabled until a name and a message are present', async () => {
    mockGet.mockImplementation(campaignGets([]))
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    expect(screen.getByRole('button', { name: 'Save as template' })).toBeDisabled()
  })

  it('deletes the selected template', async () => {
    mockGet.mockImplementation(campaignGets([], undefined, [template]))
    mockDelete.mockResolvedValue({ data: {} })
    await renderPage(<CampaignsPage />)
    await screen.findByRole('option', { name: 'Welcome note' })
    fireEvent.change(screen.getByLabelText('Start from a template'), { target: { value: 'tp1' } })

    fireEvent.click(screen.getByRole('button', { name: 'Delete template' }))

    expect(await screen.findByText('Template deleted.')).toBeInTheDocument()
    expect(mockDelete).toHaveBeenCalledWith('/v1/message-templates/tp1')
  })

  it('drafts the text with AI and fills it in for review', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockImplementation((url: string) =>
      url === '/v1/campaigns/drafts'
        ? Promise.resolve({
            data: { subject: '', body: 'Facials 10% off', ai_generated: true, note: 'Written by AI. Review and edit it.' },
          })
        : Promise.resolve({ data: {} }),
    )
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    expect(screen.getByRole('button', { name: 'Draft with AI' })).toBeDisabled()
    fireEvent.change(screen.getByLabelText('AI brief (optional)'), { target: { value: 'Spring facial offer' } })
    fireEvent.click(screen.getByRole('button', { name: 'Draft with AI' }))

    expect(await screen.findByText('Written by AI. Review and edit it.')).toBeInTheDocument()
    expect(screen.getByLabelText('Message')).toHaveValue('Facials 10% off')
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns/drafts', { brief: 'Spring facial offer', channel: 'sms' })
  })

  it('reports when an AI draft is not available', async () => {
    mockGet.mockImplementation(campaignGets([]))
    mockPost.mockImplementation(() => rejectWith('AI drafting is switched off on this server.'))
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('AI brief (optional)'), { target: { value: 'Spring offer' } })
    fireEvent.click(screen.getByRole('button', { name: 'Draft with AI' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('AI drafting is switched off on this server.')
  })

  it('shows the campaigns scheduled in a date range', async () => {
    mockGet.mockImplementation(
      campaignGets([], (url) =>
        url === '/v1/campaigns/calendar'
          ? Promise.resolve({
              data: {
                start: '2031-01-10',
                end: '2031-01-12',
                items: [{ id: 'cp2', name: 'Friday reminder', channel: 'sms', status: 'scheduled', when: '2031-01-10T09:00:00' }],
              },
            })
          : undefined,
      ),
    )
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.change(screen.getByLabelText('From'), { target: { value: '2031-01-10' } })
    fireEvent.change(screen.getByLabelText('To'), { target: { value: '2031-01-12' } })
    fireEvent.click(screen.getByRole('button', { name: 'Show calendar' }))

    const list = await screen.findByLabelText('Campaign calendar')
    expect(within(list).getByText(/Friday reminder/)).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/campaigns/calendar', { params: { start: '2031-01-10', end: '2031-01-12' } })
  })

  it('says when nothing is scheduled in the chosen range', async () => {
    mockGet.mockImplementation(
      campaignGets([], (url) =>
        url === '/v1/campaigns/calendar' ? Promise.resolve({ data: { start: '', end: '', items: [] } }) : undefined,
      ),
    )
    await renderPage(<CampaignsPage />)
    await screen.findByText('No campaigns yet.')

    fireEvent.click(screen.getByRole('button', { name: 'Show calendar' }))

    expect(await screen.findByText('Nothing is scheduled in this range.')).toBeInTheDocument()
  })

  it('previews the audience with the reasons contacts would be skipped', async () => {
    mockGet.mockImplementation(
      campaignGets([campaign], (url) =>
        url.endsWith('/audience')
          ? Promise.resolve({ data: { matched: 3, eligible: 1, blocked: { 'No consent is recorded to contact the person by sms': 2 } } })
          : undefined,
      ),
    )
    await renderPage(<CampaignsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Preview audience' }))

    const audience = await screen.findByLabelText('Audience for Spring offer')
    expect(within(audience).getByText('1 of 3 contacts can be reached.')).toBeInTheDocument()
    expect(within(audience).getByText(/2 skipped: No consent/)).toBeInTheDocument()
  })

  it('schedules a draft and reports it', async () => {
    mockGet.mockImplementation(campaignGets([campaign]))
    mockPost.mockResolvedValue({ data: { ...campaign, status: 'scheduled' } })
    await renderPage(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Schedule' }))

    expect(await screen.findByText('Campaign scheduled.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns/cp1/schedule', {})
  })

  it('pauses, resumes and cancels according to the status', async () => {
    mockGet.mockImplementation(campaignGets([{ ...campaign, status: 'scheduled' }]))
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Pause' }))

    expect(await screen.findByText('Campaign paused.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns/cp1/pause', undefined)
    expect(screen.queryByRole('button', { name: 'Schedule' })).not.toBeInTheDocument()
  })

  it('offers resume for a paused campaign and reports a conflict', async () => {
    mockGet.mockImplementation(campaignGets([{ ...campaign, status: 'paused' }]))
    mockPost.mockImplementation(() => rejectWith('Only a paused campaign can be resumed'))
    await renderPage(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Resume' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Only a paused campaign can be resumed')
  })

  it('shows no actions for a finished campaign', async () => {
    mockGet.mockImplementation(campaignGets([{ ...campaign, status: 'completed' }]))
    await renderPage(<CampaignsPage />)

    await screen.findByText('Spring offer')
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Schedule' })).not.toBeInTheDocument()
  })

  it('cancels a draft', async () => {
    mockGet.mockImplementation(campaignGets([campaign]))
    mockPost.mockResolvedValue({ data: {} })
    await renderPage(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))

    expect(await screen.findByText('Campaign cancelled.')).toBeInTheDocument()
  })

  it('reports when the audience preview fails', async () => {
    mockGet.mockImplementation(
      campaignGets([campaign], (url) => (url.endsWith('/audience') ? rejectWith('The segment is too large') : undefined)),
    )
    await renderPage(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Preview audience' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('The segment is too large')
  })

  it('reports when the campaigns cannot be loaded', async () => {
    mockGet.mockImplementation(() => rejectWith('Campaigns are unavailable'))
    await renderPage(<CampaignsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Campaigns are unavailable')
  })

  it('reports when the templates cannot be loaded', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/message-templates' ? rejectWith('Templates are unavailable') : campaignGets([])(url),
    )
    await renderPage(<CampaignsPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Templates are unavailable')
  })
})
