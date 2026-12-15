import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import TeamPage from '@/app/dashboard/team/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()
const mockDelete = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => (args[0] === '/v1/auth/me' ? Promise.resolve({ data: { role: 'tenant_owner' } }) : mockGet(...args)),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

const members = [
  { id: 'u1', email: 'owner@acme.example.com', first_name: 'Olive', last_name: 'Owner', role: 'tenant_owner', is_active: true },
  { id: 'u2', email: 'rec@acme.example.com', first_name: 'Rey', last_name: 'Cep', role: 'receptionist', is_active: true },
]

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  mockDelete.mockReset()
  mockGet.mockImplementation((url: string) =>
    Promise.resolve({
      data: url === '/v1/users' ? members : [{ id: 'i1', email: 'new@acme.example.com', role: 'sales', expires_at: '2026-12-09T00:00:00' }],
    })
  )
})

it('lists members and pending invitations', async () => {
  render(<TeamPage />)

  expect(await screen.findByText(/Rey Cep · rec@acme.example.com/)).toBeInTheDocument()
  expect(screen.getByText('new@acme.example.com · sales')).toBeInTheDocument()
})

it('sends an invitation with the chosen role and refreshes the list', async () => {
  mockPost.mockResolvedValue({ data: {} })
  render(<TeamPage />)
  await screen.findByText(/Rey Cep/)

  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'friend@example.com' } })
  fireEvent.change(screen.getByLabelText('Role'), { target: { value: 'support' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Send invitation' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/users/invitations', { email: 'friend@example.com', role: 'support' })
  expect(await screen.findByText('Invitation sent to friend@example.com.')).toBeInTheDocument()
  await waitFor(() => expect(mockGet).toHaveBeenCalledTimes(4))
})

it('shows the server reason when an invitation is refused', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'Only an owner can grant the owner role' } } })
  render(<TeamPage />)
  await screen.findByText(/Rey Cep/)

  fireEvent.change(screen.getByLabelText('Email'), { target: { value: 'boss@example.com' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Send invitation' }))
  })

  expect(await screen.findByText('Only an owner can grant the owner role')).toBeInTheDocument()
})

it('changes a member role and revokes a pending invitation', async () => {
  mockPatch.mockResolvedValue({ data: {} })
  mockDelete.mockResolvedValue({ status: 204 })
  render(<TeamPage />)
  await screen.findByText(/Rey Cep/)

  fireEvent.change(screen.getByLabelText('Role for rec@acme.example.com'), { target: { value: 'manager' } })
  await waitFor(() =>
    expect(mockPatch).toHaveBeenCalledWith('/v1/users/u2/role', { role: 'manager' })
  )

  fireEvent.click(screen.getByRole('button', { name: 'Revoke' }))
  await waitFor(() => expect(mockDelete).toHaveBeenCalledWith('/v1/users/invitations/i1'))
})

it('does not offer to change the owner role', async () => {
  render(<TeamPage />)
  await screen.findByText(/Rey Cep/)

  expect(screen.getByLabelText('Role for owner@acme.example.com')).toBeDisabled()
})
