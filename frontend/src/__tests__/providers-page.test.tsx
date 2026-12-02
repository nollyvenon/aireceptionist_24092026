import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import ProvidersPage from '@/app/dashboard/settings/providers/page'
import type { ProviderState } from '@/lib/providers'
import {
  disconnectProvider,
  fetchProviders,
  fetchRole,
  saveProvider,
  testProvider,
} from '@/lib/providers'

jest.mock('@/lib/providers', () => {
  const actual = jest.requireActual('@/lib/providers')
  return {
    ...actual,
    fetchProviders: jest.fn(),
    fetchRole: jest.fn(),
    saveProvider: jest.fn(),
    testProvider: jest.fn(),
    disconnectProvider: jest.fn(),
  }
})

const mockedFetchProviders = fetchProviders as jest.MockedFunction<typeof fetchProviders>
const mockedFetchRole = fetchRole as jest.MockedFunction<typeof fetchRole>
const mockedSave = saveProvider as jest.MockedFunction<typeof saveProvider>
const mockedTest = testProvider as jest.MockedFunction<typeof testProvider>
const mockedDisconnect = disconnectProvider as jest.MockedFunction<typeof disconnectProvider>

const FIELDS = {
  twilio: [
    { name: 'account_sid', label: 'Account SID', secret: false, hint: 'starts with AC and has 34 characters.' },
    { name: 'auth_token', label: 'Auth token', secret: true, hint: 'is 32 hexadecimal characters.' },
  ],
  openai: [{ name: 'api_key', label: 'API key', secret: true, hint: 'starts with sk-.' }],
  elevenlabs: [{ name: 'api_key', label: 'API key', secret: true, hint: 'is at least 20 characters.' }],
  stripe: [
    { name: 'secret_key', label: 'Secret key', secret: true, hint: 'starts with sk_test_ or sk_live_.' },
    { name: 'publishable_key', label: 'Publishable key', secret: false, hint: 'starts with pk_test_.' },
  ],
}

function provider(overrides: Partial<ProviderState> & Pick<ProviderState, 'provider' | 'label'>): ProviderState {
  return {
    description: '',
    status: 'not_connected',
    configured: false,
    mode: null,
    fields: FIELDS[overrides.provider as keyof typeof FIELDS],
    last_tested_at: null,
    last_test_ok: null,
    last_test_message: null,
    updated_at: null,
    ...overrides,
  }
}

const SAMPLE: ProviderState[] = [
  provider({
    provider: 'twilio',
    label: 'Twilio',
    status: 'connected',
    configured: true,
    last_tested_at: '2026-12-02T10:00:00',
    last_test_ok: true,
    last_test_message: 'Connected to Twilio.',
  }),
  provider({
    provider: 'openai',
    label: 'OpenAI',
    status: 'untested',
    configured: true,
    updated_at: '2026-12-02T09:00:00',
  }),
  provider({ provider: 'elevenlabs', label: 'ElevenLabs' }),
  provider({
    provider: 'stripe',
    label: 'Stripe',
    status: 'failed',
    configured: true,
    mode: 'test',
    last_tested_at: '2026-12-02T10:30:00',
    last_test_ok: false,
    last_test_message: 'Stripe rejected these credentials.',
  }),
]

function axiosError(detail: unknown): Error {
  return Object.assign(new Error('Request failed'), {
    isAxiosError: true,
    response: { data: { detail } },
  })
}

function card(label: string) {
  return within(screen.getByRole('region', { name: label }))
}

async function renderOwnerPage(items: ProviderState[] = SAMPLE) {
  mockedFetchRole.mockResolvedValue('tenant_owner')
  mockedFetchProviders.mockResolvedValue(items)
  render(<ProvidersPage />)
  await screen.findByRole('region', { name: 'Twilio' })
}

describe('ProvidersPage', () => {
  beforeEach(() => {
    jest.clearAllMocks()
  })

  it('shows every provider with its status and the mode of its key', async () => {
    await renderOwnerPage()

    expect(card('Twilio').getByText('Connected')).toBeInTheDocument()
    expect(card('OpenAI').getByText('Saved, not tested')).toBeInTheDocument()
    expect(card('ElevenLabs').getByText('Not connected')).toBeInTheDocument()
    expect(card('Stripe').getByText('Test mode')).toBeInTheDocument()
    expect(card('Stripe').getByText('Test failed')).toBeInTheDocument()
    expect(card('Twilio').getByText(/Connected to Twilio\./)).toBeInTheDocument()
  })

  it('explains that only owners and managers can use the page and loads no provider data', async () => {
    mockedFetchRole.mockResolvedValue('receptionist')

    render(<ProvidersPage />)

    expect(await screen.findByText(/Only workspace owners and managers/)).toBeInTheDocument()
    expect(mockedFetchProviders).not.toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Save credentials' })).not.toBeInTheDocument()
  })

  it('saves credentials, reports success and clears the secret inputs', async () => {
    await renderOwnerPage()
    mockedSave.mockResolvedValue(provider({ provider: 'openai', label: 'OpenAI', status: 'untested', configured: true }))

    const input = card('OpenAI').getByLabelText('API key')
    fireEvent.change(input, { target: { value: 'sk-' + 'c'.repeat(24) } })
    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Save credentials' }))

    expect(await card('OpenAI').findByText(/Saved\. Test the connection/)).toBeInTheDocument()
    expect(mockedSave).toHaveBeenCalledWith('openai', { api_key: 'sk-' + 'c'.repeat(24) })
    expect(input).toHaveValue('')
  })

  it('shows every validation problem the server reports when saving fails', async () => {
    await renderOwnerPage()
    mockedSave.mockRejectedValue(axiosError(['API key: starts with sk-.', 'Unknown field(s): org.']))

    fireEvent.change(card('OpenAI').getByLabelText('API key'), { target: { value: 'nope' } })
    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Save credentials' }))

    expect(await card('OpenAI').findByRole('alert')).toHaveTextContent(
      'API key: starts with sk-. Unknown field(s): org.',
    )
  })

  it('disables saving while the request is pending', async () => {
    await renderOwnerPage()
    mockedSave.mockReturnValue(new Promise(() => undefined))

    fireEvent.change(card('OpenAI').getByLabelText('API key'), { target: { value: 'sk-' + 'c'.repeat(24) } })
    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Save credentials' }))

    expect(await card('OpenAI').findByRole('button', { name: 'Saving...' })).toBeDisabled()
  })

  it('runs a connection test and shows the provider result', async () => {
    await renderOwnerPage()
    mockedTest.mockResolvedValue(
      provider({
        provider: 'openai',
        label: 'OpenAI',
        status: 'connected',
        configured: true,
        last_test_ok: true,
        last_test_message: 'Connected to OpenAI.',
      }),
    )

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Test connection' }))

    expect(await card('OpenAI').findByRole('status')).toHaveTextContent('Connected to OpenAI.')
    expect(card('OpenAI').getByText('Connected')).toBeInTheDocument()
    expect(mockedTest).toHaveBeenCalledWith('openai')
  })

  it('shows a failed test without marking the provider connected', async () => {
    await renderOwnerPage()
    mockedTest.mockResolvedValue(
      provider({
        provider: 'openai',
        label: 'OpenAI',
        status: 'failed',
        configured: true,
        last_test_ok: false,
        last_test_message: 'OpenAI rejected these credentials.',
      }),
    )

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Test connection' }))

    expect(await card('OpenAI').findByRole('alert')).toHaveTextContent('OpenAI rejected these credentials.')
    expect(card('OpenAI').getByText('Test failed')).toBeInTheDocument()
  })

  it('shows the server message when a test cannot run', async () => {
    await renderOwnerPage()
    mockedTest.mockRejectedValue(axiosError('The saved credentials cannot be read. Save them again.'))

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Test connection' }))

    expect(await card('OpenAI').findByRole('alert')).toHaveTextContent(
      'The saved credentials cannot be read. Save them again.',
    )
  })

  it('keeps test and disconnect unavailable until a provider is connected', async () => {
    await renderOwnerPage()

    expect(card('ElevenLabs').getByRole('button', { name: 'Test connection' })).toBeDisabled()
    expect(card('ElevenLabs').queryByRole('button', { name: 'Disconnect' })).not.toBeInTheDocument()
  })

  it('asks for confirmation before removing a connection', async () => {
    await renderOwnerPage()
    mockedDisconnect.mockResolvedValue(undefined)

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Disconnect' }))
    expect(card('OpenAI').getByText(/Remove the saved OpenAI credentials/)).toBeInTheDocument()

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Cancel' }))
    expect(mockedDisconnect).not.toHaveBeenCalled()

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Disconnect' }))
    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Confirm disconnect' }))

    expect(await card('OpenAI').findByText('Not connected')).toBeInTheDocument()
    expect(mockedDisconnect).toHaveBeenCalledWith('openai')
    expect(card('OpenAI').getByRole('status')).toHaveTextContent('Disconnected.')
  })

  it('keeps the confirmation open and shows the reason when removal fails', async () => {
    await renderOwnerPage()
    mockedDisconnect.mockRejectedValue(axiosError('Provider is not connected'))

    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Disconnect' }))
    fireEvent.click(card('OpenAI').getByRole('button', { name: 'Confirm disconnect' }))

    expect(await card('OpenAI').findByRole('alert')).toHaveTextContent('Provider is not connected')
    expect(card('OpenAI').getByRole('button', { name: 'Confirm disconnect' })).toBeEnabled()
  })

  it('reports when the provider list cannot be loaded', async () => {
    mockedFetchRole.mockResolvedValue('tenant_owner')
    mockedFetchProviders.mockRejectedValue(new Error('network down'))

    render(<ProvidersPage />)

    expect(await screen.findByRole('alert')).toHaveTextContent('Could not load provider connections.')
  })
})
