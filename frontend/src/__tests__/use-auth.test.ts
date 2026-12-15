import { renderHook, act } from '@testing-library/react'
import { useAuth } from '@/hooks/useAuth'

const mockPost = jest.fn()

jest.mock('@/lib/api', () => ({
  __esModule: true,
  default: { post: (...args: unknown[]) => mockPost(...args) },
}))

describe('useAuth', () => {
  beforeEach(() => {
    mockPost.mockReset()
    localStorage.clear()
  })

  it('logs in, stores the access token and returns the response body', async () => {
    mockPost.mockResolvedValue({ data: { access_token: 'tok-1', token_type: 'bearer' } })
    const { result } = renderHook(() => useAuth())

    let body: unknown
    await act(async () => {
      body = await result.current.login('owner@example.com', 'Secret2026')
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/login', { email: 'owner@example.com', password: 'Secret2026' })
    expect(localStorage.getItem('token')).toBe('tok-1')
    expect(body).toEqual({ access_token: 'tok-1', token_type: 'bearer' })
  })

  it('sends the two-factor code when one is given', async () => {
    mockPost.mockResolvedValue({ data: { access_token: 'tok-2' } })
    const { result } = renderHook(() => useAuth())

    await act(async () => {
      await result.current.login('owner@example.com', 'Secret2026', '246810')
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/login', {
      email: 'owner@example.com',
      password: 'Secret2026',
      mfa_code: '246810',
    })
  })

  it('does not store a token when login fails', async () => {
    mockPost.mockRejectedValue(new Error('Invalid credentials'))
    const { result } = renderHook(() => useAuth())

    await act(async () => {
      await expect(result.current.login('owner@example.com', 'wrong')).rejects.toThrow('Invalid credentials')
    })
    expect(localStorage.getItem('token')).toBeNull()
  })

  it('registers, stores the access token and returns the response body', async () => {
    mockPost.mockResolvedValue({ data: { access_token: 'tok-3' } })
    const { result } = renderHook(() => useAuth())

    await act(async () => {
      await result.current.register('new@example.com', 'Engine2026x', 'Acme', 'acme', 'Ada', 'Lovelace')
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/register', {
      email: 'new@example.com',
      password: 'Engine2026x',
      tenant_name: 'Acme',
      tenant_slug: 'acme',
      first_name: 'Ada',
      last_name: 'Lovelace',
    })
    expect(localStorage.getItem('token')).toBe('tok-3')
  })

  it('logs out on the server and removes the stored token', async () => {
    localStorage.setItem('token', 'tok-4')
    mockPost.mockResolvedValue({ status: 204 })
    const { result } = renderHook(() => useAuth())

    await act(async () => {
      await result.current.logout()
    })

    expect(mockPost).toHaveBeenCalledWith('/v1/auth/logout')
    expect(localStorage.getItem('token')).toBeNull()
  })

  it('still removes the token when the server cannot be reached during logout', async () => {
    localStorage.setItem('token', 'tok-5')
    mockPost.mockRejectedValue(new Error('Network Error'))
    const { result } = renderHook(() => useAuth())

    await act(async () => {
      await expect(result.current.logout()).rejects.toThrow('Network Error')
    })
    expect(localStorage.getItem('token')).toBeNull()
  })
})
