'use client'

import { useCallback } from 'react'
import api from '@/lib/api'

export const useAuth = () => {
  const login = useCallback(async (email: string, password: string, mfaCode?: string) => {
    const response = await api.post('/v1/auth/login', {
      email,
      password,
      ...(mfaCode ? { mfa_code: mfaCode } : {}),
    })
    const { access_token } = response.data
    localStorage.setItem('token', access_token)
    return response.data
  }, [])

  const register = useCallback(async (
    email: string,
    password: string,
    tenant_name: string,
    tenant_slug: string,
    first_name?: string,
    last_name?: string
  ) => {
    const response = await api.post('/v1/auth/register', {
      email,
      password,
      tenant_name,
      tenant_slug,
      first_name,
      last_name,
    })
    const { access_token } = response.data
    localStorage.setItem('token', access_token)
    return response.data
  }, [])

  /** Ends every session on the server, then forgets the token in this browser. */
  const logout = useCallback(async () => {
    try {
      await api.post('/v1/auth/logout')
    } finally {
      localStorage.removeItem('token')
    }
  }, [])

  return { login, register, logout }
}
