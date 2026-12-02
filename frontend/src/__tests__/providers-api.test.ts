import api from '@/lib/api'
import {
  describeError,
  disconnectProvider,
  fetchProviders,
  fetchRole,
  saveProvider,
  testProvider,
} from '@/lib/providers'

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { get: jest.fn(), put: jest.fn(), post: jest.fn(), delete: jest.fn() },
}))

const mocked = api as unknown as Record<'get' | 'put' | 'post' | 'delete', jest.Mock>

function axiosError(detail: unknown): Error {
  return Object.assign(new Error('Request failed'), {
    isAxiosError: true,
    response: { data: detail === undefined ? {} : { detail } },
  })
}

describe('provider API client', () => {
  beforeEach(() => {
    jest.clearAllMocks()
  })

  it('lists the providers from the items envelope', async () => {
    mocked.get.mockResolvedValue({ data: { items: [{ provider: 'twilio' }] } })

    await expect(fetchProviders()).resolves.toEqual([{ provider: 'twilio' }])
    expect(mocked.get).toHaveBeenCalledWith('/v1/providers')
  })

  it('saves credentials for one provider', async () => {
    mocked.put.mockResolvedValue({ data: { provider: 'openai', status: 'untested' } })

    const saved = await saveProvider('openai', { api_key: 'sk-value' })

    expect(saved).toEqual({ provider: 'openai', status: 'untested' })
    expect(mocked.put).toHaveBeenCalledWith('/v1/providers/openai', { credentials: { api_key: 'sk-value' } })
  })

  it('runs a connection test and disconnects a provider', async () => {
    mocked.post.mockResolvedValue({ data: { provider: 'stripe', status: 'connected' } })
    mocked.delete.mockResolvedValue({ data: { status: 'disconnected' } })

    await expect(testProvider('stripe')).resolves.toEqual({ provider: 'stripe', status: 'connected' })
    await disconnectProvider('stripe')

    expect(mocked.post).toHaveBeenCalledWith('/v1/providers/stripe/test')
    expect(mocked.delete).toHaveBeenCalledWith('/v1/providers/stripe')
  })

  it('returns the signed-in role', async () => {
    mocked.get.mockResolvedValue({ data: { role: 'manager' } })

    await expect(fetchRole()).resolves.toBe('manager')
    expect(mocked.get).toHaveBeenCalledWith('/v1/auth/me')
  })
})

describe('describeError', () => {
  it('uses a string detail from the API', () => {
    expect(describeError(axiosError('Connect this provider before testing it.'), 'fallback'))
      .toBe('Connect this provider before testing it.')
  })

  it('joins every problem when the API returns a list of messages', () => {
    expect(describeError(axiosError(['API key is required.', 'Unknown field(s): org.']), 'fallback'))
      .toBe('API key is required. Unknown field(s): org.')
  })

  it('reads the message of validation objects returned by FastAPI', () => {
    expect(describeError(axiosError([{ msg: 'field required' }, 'Auth token is required.']), 'fallback'))
      .toBe('field required Auth token is required.')
  })

  it('falls back when the detail is missing, empty or unusable', () => {
    expect(describeError(axiosError(undefined), 'fallback')).toBe('fallback')
    expect(describeError(axiosError(''), 'fallback')).toBe('fallback')
    expect(describeError(axiosError([]), 'fallback')).toBe('fallback')
  })

  it('ignores list items without a text message and falls back when none remain', () => {
    expect(describeError(axiosError([null, { loc: ['body'] }, 42]), 'fallback')).toBe('fallback')
    expect(describeError(axiosError([{ loc: ['body'] }, 'Auth token is required.']), 'fallback')).toBe(
      'Auth token is required.',
    )
  })

  it('falls back for errors that are not from the API', () => {
    expect(describeError(new Error('network down'), 'fallback')).toBe('fallback')
    expect(describeError('plain string', 'fallback')).toBe('fallback')
  })
})
