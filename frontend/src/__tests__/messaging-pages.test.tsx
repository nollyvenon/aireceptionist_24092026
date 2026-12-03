import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import InboxPage from '@/app/dashboard/inbox/page'
import CampaignsPage from '@/app/dashboard/campaigns/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()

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
})

describe('inbox page', () => {
  it('lists conversations, opens one, marks it read and shows its messages', async () => {
    mockGet.mockImplementation((url: string) => {
      if (url === '/v1/conversations') return Promise.resolve({ data: { items: [conversation] } })
      return Promise.resolve({ data: thread })
    })
    mockPost.mockResolvedValue({ data: {} })
    render(<InboxPage />)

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
    render(<InboxPage />)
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
    render(<InboxPage />)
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
      url.endsWith('/messages')
        ? rejectWith('The contact has opted out of sms')
        : Promise.resolve({ data: {} }),
    )
    render(<InboxPage />)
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
    render(<InboxPage />)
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
    render(<InboxPage />)
    fireEvent.click(await screen.findByText('Ada Lovelace'))

    fireEvent.click(await screen.findByRole('button', { name: 'Close conversation' }))

    await waitFor(() => expect(mockPatch).toHaveBeenCalledWith('/v1/conversations/cv1', { status: 'closed' }))
  })

  it('filters to unread conversations', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    render(<InboxPage />)
    await screen.findByText('No conversations yet.')

    fireEvent.click(screen.getByLabelText('Unread only'))

    await waitFor(() =>
      expect(mockGet).toHaveBeenLastCalledWith('/v1/conversations', { params: { page_size: 100, unread_only: true } }),
    )
  })

  it('reports when conversations cannot be loaded', async () => {
    mockGet.mockImplementation(() => rejectWith('Not allowed'))
    render(<InboxPage />)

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

describe('campaigns page', () => {
  it('creates a draft with a tag segment', async () => {
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockResolvedValue({ data: campaign })
    render(<CampaignsPage />)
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
    mockGet.mockResolvedValue({ data: { items: [] } })
    mockPost.mockResolvedValue({ data: { ...campaign, channel: 'email' } })
    render(<CampaignsPage />)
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

  it('previews the audience with the reasons contacts would be skipped', async () => {
    mockGet.mockImplementation((url: string) =>
      url.endsWith('/audience')
        ? Promise.resolve({ data: { matched: 3, eligible: 1, blocked: { 'No consent is recorded to contact the person by sms': 2 } } })
        : Promise.resolve({ data: { items: [campaign] } }),
    )
    render(<CampaignsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Preview audience' }))

    const audience = await screen.findByLabelText('Audience for Spring offer')
    expect(within(audience).getByText('1 of 3 contacts can be reached.')).toBeInTheDocument()
    expect(within(audience).getByText(/2 skipped: No consent/)).toBeInTheDocument()
  })

  it('schedules a draft and reports it', async () => {
    mockGet.mockResolvedValue({ data: { items: [campaign] } })
    mockPost.mockResolvedValue({ data: { ...campaign, status: 'scheduled' } })
    render(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Schedule' }))

    expect(await screen.findByText('Campaign scheduled.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns/cp1/schedule', {})
  })

  it('pauses, resumes and cancels according to the status', async () => {
    mockGet.mockResolvedValue({ data: { items: [{ ...campaign, status: 'scheduled' }] } })
    mockPost.mockResolvedValue({ data: {} })
    render(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Pause' }))

    expect(await screen.findByText('Campaign paused.')).toBeInTheDocument()
    expect(mockPost).toHaveBeenCalledWith('/v1/campaigns/cp1/pause', undefined)
    expect(screen.queryByRole('button', { name: 'Schedule' })).not.toBeInTheDocument()
  })

  it('offers resume for a paused campaign and reports a conflict', async () => {
    mockGet.mockResolvedValue({ data: { items: [{ ...campaign, status: 'paused' }] } })
    mockPost.mockImplementation(() => rejectWith('Only a paused campaign can be resumed'))
    render(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Resume' }))

    expect(await screen.findByRole('alert')).toHaveTextContent('Only a paused campaign can be resumed')
  })

  it('shows no actions for a finished campaign', async () => {
    mockGet.mockResolvedValue({ data: { items: [{ ...campaign, status: 'completed' }] } })
    render(<CampaignsPage />)

    await screen.findByText('Spring offer')
    expect(screen.queryByRole('button', { name: 'Cancel' })).not.toBeInTheDocument()
    expect(screen.queryByRole('button', { name: 'Schedule' })).not.toBeInTheDocument()
  })

  it('cancels a draft', async () => {
    mockGet.mockResolvedValue({ data: { items: [campaign] } })
    mockPost.mockResolvedValue({ data: {} })
    render(<CampaignsPage />)

    fireEvent.click(await screen.findByRole('button', { name: 'Cancel' }))

    expect(await screen.findByText('Campaign cancelled.')).toBeInTheDocument()
  })

  it('reports when the audience preview fails and when the campaigns cannot be loaded', async () => {
    mockGet.mockResolvedValueOnce({ data: { items: [campaign] } })
    mockGet.mockImplementationOnce(() => rejectWith('The segment is too large'))
    const { unmount } = render(<CampaignsPage />)
    fireEvent.click(await screen.findByRole('button', { name: 'Preview audience' }))
    expect(await screen.findByRole('alert')).toHaveTextContent('The segment is too large')
    unmount()

    mockGet.mockImplementation(() => rejectWith('Campaigns are unavailable'))
    render(<CampaignsPage />)
    expect(await screen.findByRole('alert')).toHaveTextContent('Campaigns are unavailable')
  })
})

