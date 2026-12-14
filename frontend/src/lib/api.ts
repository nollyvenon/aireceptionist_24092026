import axios, { AxiosInstance, AxiosError } from 'axios'

export const API_BASE_URL = process.env.NEXT_PUBLIC_API_URL || 'http://localhost:8000/api'

const api: AxiosInstance = axios.create({
  baseURL: API_BASE_URL,
  headers: {
    'Content-Type': 'application/json',
  },
})

// Add token to requests
api.interceptors.request.use((config) => {
  const token = typeof window !== 'undefined' ? localStorage.getItem('token') : null
  if (token) {
    config.headers.Authorization = `Bearer ${token}`
  }
  return config
})

// Handle errors
api.interceptors.response.use(
  (response) => response,
  (error: AxiosError) => {
    if (error.response?.status === 401) {
      if (typeof window !== 'undefined') {
        localStorage.removeItem('token')
        window.location.href = '/auth/login'
      }
    }
    return Promise.reject(error)
  }
)

export default api

/** The server's own message for a failed request, or the fallback when there is none. */
export function errorDetail(err: unknown, fallback: string): string {
  const response = (err as AxiosError<{ detail?: unknown }>)?.response
  const detail = response?.data?.detail
  if (typeof detail === 'string' && detail.length > 0) return detail
  // Errors without a server response (network failures) carry a readable message of their own.
  if (!response && err instanceof Error && err.message) return err.message
  return fallback
}
