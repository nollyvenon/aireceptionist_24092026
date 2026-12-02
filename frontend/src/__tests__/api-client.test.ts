import type { AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import api from '@/lib/api'

type Seen = { config?: InternalAxiosRequestConfig }

// Replaces the network adapter so requests resolve or reject with a chosen status.
function respondWith(status: number, seen: Seen) {
  return (config: InternalAxiosRequestConfig): Promise<AxiosResponse> => {
    seen.config = config
    const response = { data: {}, status, statusText: String(status), headers: {}, config }
    if (status >= 400) {
      return Promise.reject(
        Object.assign(new Error(`Request failed with status code ${status}`), {
          config,
          response,
          isAxiosError: true,
        }),
      )
    }
    return Promise.resolve(response as AxiosResponse)
  }
}

describe('API client', () => {
  const originalLocation = window.location

  beforeEach(() => {
    localStorage.clear()
    delete (window as Partial<Window>).location
    ;(window as { location: unknown }).location = { href: 'http://localhost/dashboard' }
  })

  afterEach(() => {
    ;(window as { location: unknown }).location = originalLocation
  })

  it('targets the API base URL', () => {
    expect(api.defaults.baseURL).toBe('http://localhost:8000/api')
  })

  it('sends the stored session token as a bearer credential', async () => {
    localStorage.setItem('token', 'session-token')
    const seen: Seen = {}
    api.defaults.adapter = respondWith(200, seen)

    await api.get('/v1/auth/me')

    expect(seen.config?.headers.Authorization).toBe('Bearer session-token')
  })

  it('sends no authorization header when nobody is signed in', async () => {
    const seen: Seen = {}
    api.defaults.adapter = respondWith(200, seen)

    await api.get('/v1/auth/me')

    expect(seen.config?.headers.Authorization).toBeUndefined()
  })

  it('clears the session and sends the browser to sign-in on 401', async () => {
    localStorage.setItem('token', 'expired-token')
    api.defaults.adapter = respondWith(401, {})

    await expect(api.get('/v1/auth/me')).rejects.toThrow('Request failed with status code 401')

    expect(localStorage.getItem('token')).toBeNull()
    expect(window.location.href).toBe('/auth/login')
  })

  it('keeps the session and does not redirect for other failures', async () => {
    localStorage.setItem('token', 'session-token')
    api.defaults.adapter = respondWith(500, {})

    await expect(api.get('/v1/contacts')).rejects.toThrow('Request failed with status code 500')

    expect(localStorage.getItem('token')).toBe('session-token')
    expect(window.location.href).toBe('http://localhost/dashboard')
  })
})
