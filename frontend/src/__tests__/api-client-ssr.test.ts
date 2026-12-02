/**
 * @jest-environment node
 */
import type { AxiosResponse, InternalAxiosRequestConfig } from 'axios'
import api from '@/lib/api'

describe('API client during server rendering', () => {
  it('runs without a window and attaches no credentials', async () => {
    expect(typeof window).toBe('undefined')

    let sent: InternalAxiosRequestConfig | undefined
    api.defaults.adapter = (config: InternalAxiosRequestConfig): Promise<AxiosResponse> => {
      sent = config
      return Promise.resolve({ data: {}, status: 200, statusText: 'OK', headers: {}, config })
    }

    await api.get('/v1/auth/me')

    expect(sent?.headers.Authorization).toBeUndefined()
  })
})
