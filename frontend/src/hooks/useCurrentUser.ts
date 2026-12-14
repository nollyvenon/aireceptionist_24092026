'use client'

import { useEffect, useState } from 'react'
import api from '@/lib/api'

export interface CurrentUser {
  role: string
}

/**
 * The signed-in user's role, from the API. `role` is null until the request
 * finishes, and stays null if the request fails. Controls treat a null role as
 * "no extra rights", so a failed lookup hides controls rather than exposing them.
 */
export function useCurrentUser(): { role: string | null; loading: boolean } {
  const [role, setRole] = useState<string | null>(null)
  const [loading, setLoading] = useState(true)

  useEffect(() => {
    let active = true
    // Promise.resolve().then() turns a synchronous failure into a handled rejection.
    Promise.resolve()
      .then(() => api.get<CurrentUser>('/v1/auth/me'))
      .then(({ data }) => {
        if (active) setRole(data.role)
      })
      .catch(() => {
        if (active) setRole(null)
      })
      .finally(() => {
        if (active) setLoading(false)
      })
    return () => {
      active = false
    }
  }, [])

  return { role, loading }
}
