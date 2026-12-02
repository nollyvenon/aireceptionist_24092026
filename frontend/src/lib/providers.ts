import axios from 'axios'
import api from '@/lib/api'

export type ProviderStatus = 'not_connected' | 'untested' | 'connected' | 'failed'

export interface ProviderField {
  name: string
  label: string
  secret: boolean
  hint: string
}

export interface ProviderState {
  provider: string
  label: string
  description: string
  status: ProviderStatus
  configured: boolean
  mode: 'test' | 'live' | null
  fields: ProviderField[]
  last_tested_at: string | null
  last_test_ok: boolean | null
  last_test_message: string | null
  updated_at: string | null
}

/** Roles the API allows to read and change provider connections. */
export const CONFIG_ROLES: readonly string[] = ['tenant_owner', 'manager']

export async function fetchRole(): Promise<string> {
  const { data } = await api.get<{ role: string }>('/v1/auth/me')
  return data.role
}

export async function fetchProviders(): Promise<ProviderState[]> {
  const { data } = await api.get<{ items: ProviderState[] }>('/v1/providers')
  return data.items
}

export async function saveProvider(provider: string, credentials: Record<string, string>): Promise<ProviderState> {
  const { data } = await api.put<ProviderState>(`/v1/providers/${provider}`, { credentials })
  return data
}

export async function testProvider(provider: string): Promise<ProviderState> {
  const { data } = await api.post<ProviderState>(`/v1/providers/${provider}/test`)
  return data
}

export async function disconnectProvider(provider: string): Promise<void> {
  await api.delete(`/v1/providers/${provider}`)
}

/**
 * The message the API sent for a failed request, or the fallback when there is none.
 * FastAPI returns a string, a list of strings, or a list of objects with a `msg` field.
 */
export function describeError(error: unknown, fallback: string): string {
  if (!axios.isAxiosError(error)) {
    return fallback
  }
  const detail: unknown = error.response?.data?.detail
  if (typeof detail === 'string' && detail.trim()) {
    return detail
  }
  if (Array.isArray(detail)) {
    const messages = detail
      .map((item: unknown) => {
        if (typeof item === 'string') return item
        const msg = (item as { msg?: unknown } | null)?.msg
        return typeof msg === 'string' ? msg : ''
      })
      .filter((message) => message.length > 0)
    if (messages.length > 0) {
      return messages.join(' ')
    }
  }
  return fallback
}
