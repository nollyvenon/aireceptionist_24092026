import { fireEvent, render, screen, waitFor } from '@testing-library/react'
import PlansPage from '@/app/admin/plans/page'

const mockGet = jest.fn()
const mockPost = jest.fn()
const mockPatch = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
      post: (...args: unknown[]) => mockPost(...args),
      patch: (...args: unknown[]) => mockPatch(...args),
    },
  }
})

const STARTER = {
  id: 'p1',
  code: 'starter',
  name: 'Starter',
  monthly_price_cents: 4900,
  currency: 'USD',
  calls_per_month: 500,
  sms_per_month: 200,
  max_seats: 3,
  is_active: true,
  sort_order: 1,
  created_at: '2026-01-01T00:00:00',
  updated_at: '2026-01-01T00:00:00',
}
const ENTERPRISE = {
  ...STARTER,
  id: 'p2',
  code: 'enterprise',
  name: 'Enterprise',
  monthly_price_cents: null,
  is_active: false,
  sort_order: 4,
}

beforeEach(() => {
  mockGet.mockReset()
  mockPost.mockReset()
  mockPatch.mockReset()
  mockGet.mockResolvedValue({ data: [STARTER, ENTERPRISE] })
})

const field = (id: string) => document.getElementById(id) as HTMLInputElement

it('lists plans with prices, limits and availability', async () => {
  render(<PlansPage />)

  expect(await screen.findByText('Starter')).toBeInTheDocument()
  expect(screen.getByText('$49.00')).toBeInTheDocument()
  expect(screen.getByText('Priced by contract')).toBeInTheDocument()
  expect(screen.getByText('Yes')).toBeInTheDocument()
  expect(screen.getByText('No')).toBeInTheDocument()
  expect(mockGet).toHaveBeenCalledWith('/v1/platform/plans', { params: { include_inactive: true } })
})

it('says when there are no plans', async () => {
  mockGet.mockResolvedValue({ data: [] })

  render(<PlansPage />)

  expect(await screen.findByText('No plans yet.')).toBeInTheDocument()
})

it('reports a load failure with the server message, then with the fallback', async () => {
  mockGet.mockRejectedValueOnce({ response: { data: { detail: 'Not enough permissions' } } })
  const { unmount } = render(<PlansPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('Not enough permissions')
  unmount()

  mockGet.mockRejectedValueOnce({})
  render(<PlansPage />)
  expect(await screen.findByRole('alert')).toHaveTextContent('The plans could not be loaded.')
})

it('creates a plan from the form and clears it afterwards', async () => {
  mockPost.mockResolvedValue({ data: { code: 'growth' } })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.change(field('create-code'), { target: { value: 'growth' } })
  fireEvent.change(field('create-name'), { target: { value: ' Growth ' } })
  fireEvent.change(field('create-price'), { target: { value: '99.5' } })
  fireEvent.change(field('create-currency'), { target: { value: 'usd' } })
  fireEvent.change(field('create-calls'), { target: { value: '2000' } })
  fireEvent.change(field('create-sms'), { target: { value: '800' } })
  fireEvent.change(field('create-seats'), { target: { value: '8' } })
  fireEvent.change(field('create-sort'), { target: { value: '2' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Plan growth created.')
  expect(mockPost).toHaveBeenCalledWith('/v1/platform/plans', {
    code: 'growth',
    name: 'Growth',
    monthly_price_cents: 9950,
    currency: 'USD',
    calls_per_month: 2000,
    sms_per_month: 800,
    max_seats: 8,
    sort_order: 2,
  })
  await waitFor(() => expect(field('create-code').value).toBe(''))
})

it('sends a blank price as a contract plan and an empty sort order as zero', async () => {
  mockPost.mockResolvedValue({ data: { code: 'custom' } })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.change(field('create-code'), { target: { value: 'custom' } })
  fireEvent.change(field('create-calls'), { target: { value: '10' } })
  fireEvent.change(field('create-sms'), { target: { value: '10' } })
  fireEvent.change(field('create-seats'), { target: { value: '1' } })
  fireEvent.change(field('create-sort'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))

  await screen.findByRole('status')
  expect(mockPost).toHaveBeenCalledWith('/v1/platform/plans', expect.objectContaining({ monthly_price_cents: null, sort_order: 0 }))
})

it('refuses a create with a non-numeric limit before calling the server', async () => {
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.change(field('create-calls'), { target: { value: 'many' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('must be whole numbers')
  expect(mockPost).not.toHaveBeenCalled()
})

it('refuses a create with a price that is not a number', async () => {
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.change(field('create-price'), { target: { value: 'free' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('the price must be a number')
  expect(mockPost).not.toHaveBeenCalled()
})

it('shows a create failure with the server message, then with the fallback', async () => {
  mockPost.mockRejectedValueOnce({ response: { data: { detail: 'A plan with this code already exists' } } })
  render(<PlansPage />)
  await screen.findByText('Starter')
  fireEvent.change(field('create-code'), { target: { value: 'starter' } })
  fireEvent.change(field('create-calls'), { target: { value: '1' } })
  fireEvent.change(field('create-sms'), { target: { value: '1' } })
  fireEvent.change(field('create-seats'), { target: { value: '1' } })
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('A plan with this code already exists')

  mockPost.mockRejectedValueOnce({})
  fireEvent.click(screen.getByRole('button', { name: 'Create plan' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The plan could not be created.')
})

it('edits a plan, sending only the editable fields, then saves', async () => {
  mockPatch.mockResolvedValue({ data: STARTER })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
  expect(field('edit-starter-name').value).toBe('Starter')
  expect(field('edit-starter-price').value).toBe('49')
  fireEvent.change(field('edit-starter-name'), { target: { value: 'Starter Plus' } })
  fireEvent.change(field('edit-starter-price'), { target: { value: '' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))

  expect(await screen.findByRole('status')).toHaveTextContent('Plan starter saved.')
  expect(mockPatch).toHaveBeenCalledWith('/v1/platform/plans/starter', {
    name: 'Starter Plus',
    monthly_price_cents: null,
    currency: 'USD',
    calls_per_month: 500,
    sms_per_month: 200,
    max_seats: 3,
    sort_order: 1,
  })
})

it('cancels an edit without saving', async () => {
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
  fireEvent.click(screen.getByRole('button', { name: 'Cancel' }))

  expect(screen.queryByRole('button', { name: 'Save' })).not.toBeInTheDocument()
  expect(mockPatch).not.toHaveBeenCalled()
})

it('refuses an edit with invalid numbers and shows a save failure', async () => {
  mockPatch.mockRejectedValueOnce({ response: { data: { detail: 'Plan not found' } } })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getAllByRole('button', { name: 'Edit' })[0])
  fireEvent.change(field('edit-starter-seats'), { target: { value: 'x' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('must be whole numbers')
  expect(mockPatch).not.toHaveBeenCalled()

  fireEvent.change(field('edit-starter-seats'), { target: { value: '4' } })
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('Plan not found')

  mockPatch.mockRejectedValueOnce({})
  fireEvent.click(screen.getByRole('button', { name: 'Save' }))
  expect(await screen.findByRole('alert')).toHaveTextContent('The plan could not be saved.')
})

it('stops offering an active plan and offers an inactive one again', async () => {
  mockPatch.mockResolvedValue({ data: {} })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getByRole('button', { name: 'Stop offering' }))
  expect(await screen.findByRole('status')).toHaveTextContent('Plan starter is no longer offered.')
  expect(mockPatch).toHaveBeenCalledWith('/v1/platform/plans/starter', { is_active: false })

  const offerAgain = await screen.findByRole('button', { name: 'Offer again' })
  await waitFor(() => expect(offerAgain).toBeEnabled())
  fireEvent.click(offerAgain)
  await waitFor(() => expect(screen.getByRole('status')).toHaveTextContent('Plan enterprise is offered again.'))
  expect(mockPatch).toHaveBeenCalledWith('/v1/platform/plans/enterprise', { is_active: true })
})

it('shows a failure when availability cannot be changed', async () => {
  mockPatch.mockRejectedValueOnce({ response: { data: { detail: 'Plan not found' } } })
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getByRole('button', { name: 'Stop offering' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('Plan not found')
})

it('uses the fallback when an availability change fails without detail', async () => {
  mockPatch.mockRejectedValueOnce({})
  render(<PlansPage />)
  await screen.findByText('Starter')

  fireEvent.click(screen.getByRole('button', { name: 'Stop offering' }))

  expect(await screen.findByRole('alert')).toHaveTextContent('The plan could not be updated.')
})
