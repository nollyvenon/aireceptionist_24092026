'use client'

import { useCallback } from 'react'
import api from '@/lib/api'

export const useAuth = () => {
  const login = useCallback(async (email: string, password: string) => {
    const response = await api.post('/v1/auth/login', { email, password })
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

  const logout = useCallback(() => {
    localStorage.removeItem('token')
  }, [])

  return { login, register, logout }
}
