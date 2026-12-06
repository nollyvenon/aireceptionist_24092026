import { act, fireEvent, render, screen, waitFor } from '@testing-library/react'
import SettingsPage from '@/app/dashboard/settings/page'

const mockGet = jest.fn()
const mockPatch = jest.fn()
const mockPost = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
      post: (...args: unknown[]) => mockPost(...args),
    },
  }
})

const profile = {
  name: 'Acme Dental',
  email: 'front-desk@acme.example.com',
  phone: '+15551234567',
  timezone: 'America/New_York',
}

beforeEach(() => {
  mockGet.mockReset()
  mockPatch.mockReset()
  mockGet.mockResolvedValue({ data: profile })
})

it('loads the saved company details into the form', async () => {
  render(<SettingsPage />)

  expect(await screen.findByDisplayValue('Acme Dental')).toBeInTheDocument()
  expect(screen.getByDisplayValue('front-desk@acme.example.com')).toBeInTheDocument()
  expect(screen.getByDisplayValue('+15551234567')).toBeInTheDocument()
  expect(screen.getByLabelText('Timezone')).toHaveValue('America/New_York')
  expect(mockGet).toHaveBeenCalledWith('/v1/workspace')
})

it('saves the edited details to the API and confirms', async () => {
  mockPatch.mockResolvedValue({ data: { ...profile, name: 'Acme Dental Group' } })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.change(screen.getByLabelText('Company Name'), { target: { value: 'Acme Dental Group' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
  })

  expect(mockPatch).toHaveBeenCalledWith('/v1/workspace', {
    name: 'Acme Dental Group',
    email: 'front-desk@acme.example.com',
    phone: '+15551234567',
    timezone: 'America/New_York',
  })
  expect(await screen.findByText('Settings saved.')).toBeInTheDocument()
  expect(screen.getByDisplayValue('Acme Dental Group')).toBeInTheDocument()
})

it('shows the server message when a save is refused', async () => {
  mockPatch.mockRejectedValue({
    response: { data: { detail: 'That email is already used by another workspace' } },
  })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Save Changes' }))
  })

  expect(await screen.findByRole('alert')).toHaveTextContent('That email is already used by another workspace')
  expect(screen.queryByText('Settings saved.')).not.toBeInTheDocument()
})

it('adds a phone number through the API and confirms', async () => {
  mockPost.mockResolvedValue({ data: {} })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: '+ Add Phone Number' }))
  fireEvent.change(screen.getByLabelText('Phone Number'), { target: { value: ' +15557654321 ' } })
  fireEvent.change(screen.getByLabelText('Country (optional)'), { target: { value: 'US' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Add Number' }))
  })

  expect(mockPost).toHaveBeenCalledWith('/v1/phone-numbers', { number: '+15557654321', country: 'US' })
  expect(await screen.findByText('Added +15557654321.')).toBeInTheDocument()
})

it('shows the server message when a phone number is refused', async () => {
  mockPost.mockRejectedValue({ response: { data: { detail: 'Phone number already added' } } })
  render(<SettingsPage />)
  await screen.findByDisplayValue('Acme Dental')

  fireEvent.click(screen.getByRole('button', { name: '+ Add Phone Number' }))
  fireEvent.change(screen.getByLabelText('Phone Number'), { target: { value: '+15557654321' } })
  await act(async () => {
    fireEvent.click(screen.getByRole('button', { name: 'Add Number' }))
  })

  expect(await screen.findByText('Phone number already added')).toBeInTheDocument()
})

it('reports when the saved details cannot be loaded and keeps saving disabled', async () => {
  mockGet.mockRejectedValue({ response: { data: {} } })
  render(<SettingsPage />)

  expect(await screen.findByRole('alert')).toHaveTextContent('Could not load your company details.')
  await waitFor(() => expect(screen.getByRole('button', { name: 'Save Changes' })).toBeDisabled())
})
