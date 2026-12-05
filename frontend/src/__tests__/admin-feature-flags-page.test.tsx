import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import FeatureFlagsPage from '@/app/admin/feature-flags/page'

const mockGet = jest.fn()
const mockPut = jest.fn()
const mockDelete = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      put: (...args: unknown[]) => mockPut(...args),
      delete: (...args: unknown[]) => mockDelete(...args),
    },
  }
})

const TENANT = '11111111-1111-4111-8111-111111111111'
const OTHER_TENANT = '22222222-2222-4222-8222-222222222222'

const NEW_CHECKOUT = {
  key: 'new_checkout',
  description: 'Checkout v2',
  is_enabled: true,
  overrides: [{ tenant_id: TENANT, is_enabled: false }],
}
const BETA_REPORTS = { key: 'beta_reports', description: '', is_enabled: false, overrides: [] }

beforeEach(() => {
  mockGet.mockReset()
  mockPut.mockReset()
  mockDelete.mockReset()
  mockGet.mockResolvedValue({ data: [NEW_CHECKOUT, BETA_REPORTS] })
  mockPut.mockResolvedValue({ data: {} })
  mockDelete.mockResolvedValue({ data: {} })
})

const input = (id: string) => document.getElementById(id) as HTMLInputElement
const select = (id: string) => document.getElementById(id) as HTMLSelectElement
const flagCard = (description: string) => screen.getByText(description).closest('.rounded-md') as HTMLElement

it('lists each flag with its global value, description and overrides', async () => {
  render(<FeatureFlagsPage />)

  expect(await screen.findByText('Checkout v2')).toBeInTheDocument()
  const checkout = flagCard('Checkout v2')
  expect(within(checkout).getByText('On for everyone')).toBeInTheDocument()
  expect(within(checkout).getByRole('button', { name: 'Turn off' })).toBeInTheDocument()
  expect(within(within(checkout).getByText(TENANT).closest('li') as HTMLElement).getByText('Off')).toBeInTheDocument()

  const beta = flagCard('No description')
  expect(within(beta).getByText('Off for everyone')).toBeInTheDocument()
  expect(within(beta).getByRole('button', { name: 'Turn on' })).toBeInTheDocument()

  expect(select('override-flag').value).toBe('new_checkout')
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/feature-flags')
})

it('explains when no flags are defined and keeps the override form disabled', async () => {
  mockGet.mockResolvedValue({ data: [] })

  render(<FeatureFlagsPage />)

  expect(await screen.findByText('No flags are defined yet.')).toBeInTheDocument()
  expect(screen.getByRole('button', { name: 'Save override' })).toBeDisabled()
})

it('turns a flag off for everyone and reports the change', async () => {
  render(<FeatureFlagsPage />)

  fireEvent.click(await screen.findByRole('button', { name: 'Turn off' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Flag new_checkout is now off globally.')
  expect(mockPut).toHaveBeenCalledWith('/v1/platform/feature-flags/new_checkout', { is_enabled: false })
})

it('turns a flag on for everyone', async () => {
  render(<FeatureFlagsPage />)

  fireEvent.click(await screen.findByRole('button', { name: 'Turn on' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Flag beta_reports is now on globally.')
  expect(mockPut).toHaveBeenCalledWith('/v1/platform/feature-flags/beta_reports', { is_enabled: true })
})

it('reports a failed global change with its reason, then with a fallback', async () => {
  mockPut.mockRejectedValueOnce({ response: { data: { detail: 'Flag is locked by a migration' } } })
  mockPut.mockRejectedValueOnce({})
  render(<FeatureFlagsPage />)

  fireEvent.click(await screen.findByRole('button', { name: 'Turn off' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Flag is locked by a migration')

  await waitFor(() => expect(screen.getByRole('button', { name: 'Turn off' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Turn off' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The flag could not be changed.')
})

it('saves a new flag with a trimmed description and clears the form', async () => {
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(input('flag-key'), { target: { value: 'new_flow' } })
  fireEvent.change(input('flag-description'), { target: { value: '  Shiny flow  ' } })
  fireEvent.click(screen.getByLabelText('On for everyone'))
  fireEvent.click(screen.getByRole('button', { name: 'Save flag' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Flag new_flow saved.')
  expect(mockPut).toHaveBeenCalledWith('/v1/platform/feature-flags/new_flow', {
    is_enabled: true,
    description: 'Shiny flow',
  })
  await waitFor(() => expect(input('flag-key').value).toBe(''))
  expect(input('flag-description').value).toBe('')
  expect(screen.getByLabelText('On for everyone')).not.toBeChecked()
})

it('refuses a flag key that does not match the naming rule', async () => {
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(input('flag-key'), { target: { value: 'Bad Key' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save flag' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('A flag key is 3 to 64 lowercase letters')
  expect(mockPut).not.toHaveBeenCalled()
})

it('shows why a flag could not be saved, then a fallback when there is no reason', async () => {
  mockPut.mockRejectedValueOnce({ response: { data: { detail: 'Flag key is reserved' } } })
  mockPut.mockRejectedValueOnce({})
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(input('flag-key'), { target: { value: 'reserved_key' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save flag' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Flag key is reserved')

  await waitFor(() => expect(screen.getByRole('button', { name: 'Save flag' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Save flag' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The flag could not be saved.')
})

it('sets a workspace override for the chosen flag and clears the tenant field', async () => {
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(select('override-flag'), { target: { value: 'beta_reports' } })
  fireEvent.change(input('override-tenant'), { target: { value: ` ${OTHER_TENANT} ` } })
  fireEvent.change(select('override-value'), { target: { value: 'off' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save override' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Override saved for beta_reports.')
  expect(mockPut).toHaveBeenCalledWith(`/v1/platform/feature-flags/beta_reports/tenants/${OTHER_TENANT}`, { is_enabled: false })
  await waitFor(() => expect(input('override-tenant').value).toBe(''))
})

it('refuses a tenant id that is not a UUID', async () => {
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(input('override-tenant'), { target: { value: 'not-a-uuid' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save override' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Enter the tenant id as a UUID.')
  expect(mockPut).not.toHaveBeenCalled()
})

it('shows why an override could not be saved, then a fallback when there is no reason', async () => {
  mockPut.mockRejectedValueOnce({ response: { data: { detail: 'Tenant not found' } } })
  mockPut.mockRejectedValueOnce({})
  render(<FeatureFlagsPage />)
  await screen.findByText('Checkout v2')

  fireEvent.change(input('override-tenant'), { target: { value: TENANT } })
  fireEvent.click(screen.getByRole('button', { name: 'Save override' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Tenant not found')

  await waitFor(() => expect(screen.getByRole('button', { name: 'Save override' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Save override' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The override could not be saved.')
})

it('removes a workspace override', async () => {
  render(<FeatureFlagsPage />)

  fireEvent.click(await screen.findByRole('button', { name: 'Remove override' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Override removed for new_checkout.')
  expect(mockDelete).toHaveBeenCalledWith(`/v1/platform/feature-flags/new_checkout/tenants/${TENANT}`)
})

it('shows why an override could not be removed, then a fallback when there is no reason', async () => {
  mockDelete.mockRejectedValueOnce({ response: { data: { detail: 'Override is already gone' } } })
  mockDelete.mockRejectedValueOnce({})
  render(<FeatureFlagsPage />)

  fireEvent.click(await screen.findByRole('button', { name: 'Remove override' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Override is already gone')

  await waitFor(() => expect(screen.getByRole('button', { name: 'Remove override' })).toBeEnabled())
  fireEvent.click(screen.getByRole('button', { name: 'Remove override' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The override could not be removed.')
})

it('reports a failed load with its reason, then with a fallback', async () => {
  mockGet.mockRejectedValueOnce({ response: { data: { detail: 'Not enough permissions' } } })
  const first = render(<FeatureFlagsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
  first.unmount()

  mockGet.mockRejectedValueOnce({})
  render(<FeatureFlagsPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The feature flags could not be loaded.')
})
