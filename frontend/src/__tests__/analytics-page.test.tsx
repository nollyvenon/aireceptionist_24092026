import { fireEvent, render, screen, waitFor, within } from '@testing-library/react'
import AnalyticsPage from '@/app/dashboard/analytics/page'

const mockGet = jest.fn()

jest.mock('@/lib/api', () => {
  const actual = jest.requireActual('@/lib/api')
  return {
    __esModule: true,
    ...actual,
    default: {
      get: (...args: unknown[]) => mockGet(...args),
    },
  }
})

const overview = {
  total_calls: 40,
  answered_calls: 30,
  missed_calls: 6,
  answer_rate: 75,
  appointments_booked: 12,
  qualified_leads: 9,
  conversion_rate: 30,
  period_days: 30,
}

const calls = {
  by_date: {
    '2026-12-10': { total: 15, answered: 12, missed: 2, average_duration: 0 },
    '2026-12-11': { total: 25, answered: 18, missed: 4, average_duration: 0 },
  },
  period_days: 30,
}

const emptyOverview = {
  total_calls: 0,
  answered_calls: 0,
  missed_calls: 0,
  answer_rate: 0,
  appointments_booked: 0,
  qualified_leads: 0,
  conversion_rate: 0,
  period_days: 30,
}

const sentiment = {
  period_days: 30,
  total_calls: 4,
  counts: { positive: 2, neutral: 1, negative: 0, unscored: 1 },
  positive_share: 66.7,
}

const pipelines = [
  { id: 'p1', name: 'Sales' },
  { id: 'p2', name: 'Partners' },
]

const forecast = {
  pipeline_id: 'p1',
  currency: 'USD',
  open_deals: 3,
  open_amount: '1500.5',
  weighted_open_amount: '600',
  won_deals: 2,
  won_amount: '900',
  lost_deals: 1,
  lost_amount: '200',
  win_rate_percent: '66.7',
}

/** Answers the endpoints the sentiment and forecast cards use. */
const rejectWith = (detail: string) => Promise.reject({ response: { data: { detail } } })

function defaultRoute(url: string): Promise<unknown> {
  if (url === '/v1/analytics/overview') return Promise.resolve({ data: overview })
  if (url === '/v1/analytics/calls') return Promise.resolve({ data: calls })
  if (url === '/v1/analytics/sentiment') return Promise.resolve({ data: sentiment })
  if (url === '/v1/pipelines') return Promise.resolve({ data: pipelines })
  if (url === '/v1/deals/forecast') return Promise.resolve({ data: forecast })
  return Promise.reject(new Error(`unexpected url ${url}`))
}

function routeGet(overviewData: unknown = overview, callsData: unknown = calls) {
  mockGet.mockImplementation((url: string) => {
    if (url === '/v1/analytics/overview') return Promise.resolve({ data: overviewData })
    if (url === '/v1/analytics/calls') return Promise.resolve({ data: callsData })
    return defaultRoute(url)
  })
}

function readBlobText(blob: Blob): Promise<string> {
  return new Promise((resolve, reject) => {
    const reader = new FileReader()
    reader.onload = () => resolve(String(reader.result))
    reader.onerror = () => reject(reader.error)
    reader.readAsText(blob)
  })
}

beforeEach(() => {
  mockGet.mockReset()
  routeGet()
  global.URL.createObjectURL = jest.fn(() => 'blob:analytics-export')
  global.URL.revokeObjectURL = jest.fn()
})

afterEach(() => {
  jest.restoreAllMocks()
})

it('shows a loading state while fetching', () => {
  mockGet.mockReturnValue(new Promise(() => {}))
  render(<AnalyticsPage />)
  expect(screen.getByText('Loading analytics...')).toBeInTheDocument()
})

it('renders KPI tiles from the overview endpoint', async () => {
  render(<AnalyticsPage />)

  expect(await screen.findByTestId('kpi-total-calls')).toHaveTextContent('40')
  expect(screen.getByTestId('kpi-answer-rate')).toHaveTextContent('75.0%')
  expect(screen.getByTestId('kpi-missed-calls')).toHaveTextContent('6')
  expect(screen.getByTestId('kpi-appointments')).toHaveTextContent('12')
  expect(screen.getByTestId('kpi-qualified-leads')).toHaveTextContent('9')
  expect(screen.getByTestId('kpi-conversion-rate')).toHaveTextContent('30.0%')
  expect(mockGet).toHaveBeenCalledWith('/v1/analytics/overview', { params: { days: 30 } })
  expect(mockGet).toHaveBeenCalledWith('/v1/analytics/calls', { params: { days: 30 } })
})

it('renders the calls-over-time chart with one bar per day', async () => {
  render(<AnalyticsPage />)

  const list = await screen.findByRole('list', { name: 'Calls per day' })
  const items = within(list).getAllByRole('listitem')
  expect(items).toHaveLength(2)
  expect(items[0]).toHaveAttribute('aria-label', '2026-12-10: 15 calls, 12 answered, 2 missed')
  expect(items[1]).toHaveAttribute('aria-label', '2026-12-11: 25 calls, 18 answered, 4 missed')
})

it('renders outcome breakdown including the other bucket', async () => {
  render(<AnalyticsPage />)

  expect(await screen.findByText('Call Outcomes')).toBeInTheDocument()
  expect(screen.getByText('30 (75.0%)')).toBeInTheDocument()
  expect(screen.getByText('6 (15.0%)')).toBeInTheDocument()
  expect(screen.getByText('4 (10.0%)')).toBeInTheDocument()
})

it('shows zero percentages and an empty chart message when the total is zero with no daily data', async () => {
  routeGet({ ...overview, total_calls: 5, answered_calls: 0, missed_calls: 0 }, { by_date: {}, period_days: 30 })
  render(<AnalyticsPage />)

  expect(await screen.findByText('No call activity to chart.')).toBeInTheDocument()
  const outcomes = screen.getByText('Call Outcomes').closest('div.bg-white') as HTMLElement
  expect(within(outcomes).getAllByText('0 (0.0%)')).toHaveLength(2)
  expect(within(outcomes).getByText('5 (100.0%)')).toBeInTheDocument()
})

it('refetches both endpoints when the date range changes', async () => {
  render(<AnalyticsPage />)
  await screen.findByTestId('kpi-total-calls')

  fireEvent.change(screen.getByLabelText('Date range'), { target: { value: '90' } })

  await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/v1/analytics/overview', { params: { days: 90 } }))
  expect(mockGet).toHaveBeenCalledWith('/v1/analytics/calls', { params: { days: 90 } })
  expect(mockGet).toHaveBeenCalledWith('/v1/analytics/sentiment', { params: { days: 90 } })
  // Initial load: overview, calls, sentiment, pipelines, forecast. Range change refetches overview, calls and sentiment.
  expect(mockGet).toHaveBeenCalledTimes(8)
})

it('exports the per-day call counts as a CSV download', async () => {
  const clickSpy = jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(() => {})
  render(<AnalyticsPage />)
  await screen.findByTestId('kpi-total-calls')

  fireEvent.click(screen.getByRole('button', { name: 'Export CSV' }))

  expect(global.URL.createObjectURL).toHaveBeenCalledWith(expect.any(Blob))
  const blob = (global.URL.createObjectURL as jest.Mock).mock.calls[0][0] as Blob
  expect(blob.type).toBe('text/csv;charset=utf-8')
  expect(await readBlobText(blob)).toBe(
    'date,total_calls,answered_calls,missed_calls\n' +
      '2026-12-10,15,12,2\n' +
      '2026-12-11,25,18,4\n'
  )
  expect(clickSpy).toHaveBeenCalledTimes(1)
  expect(global.URL.revokeObjectURL).toHaveBeenCalledWith('blob:analytics-export')
  expect(document.querySelector('a[download]')).toBeNull()
})

it('names the export file after the selected range', async () => {
  let downloadName = ''
  jest.spyOn(HTMLAnchorElement.prototype, 'click').mockImplementation(function (this: HTMLAnchorElement) {
    downloadName = this.download
  })
  render(<AnalyticsPage />)
  await screen.findByTestId('kpi-total-calls')

  fireEvent.change(screen.getByLabelText('Date range'), { target: { value: '7' } })
  await waitFor(() => expect(mockGet).toHaveBeenCalledWith('/v1/analytics/calls', { params: { days: 7 } }))
  await screen.findByTestId('kpi-total-calls')
  fireEvent.click(screen.getByRole('button', { name: 'Export CSV' }))

  expect(downloadName).toBe('call-analytics-last-7-days.csv')
})

it('shows the server error message and retries on demand', async () => {
  mockGet.mockImplementation((url: string) =>
    url === '/v1/analytics/overview' || url === '/v1/analytics/calls'
      ? Promise.reject({ response: { status: 500, data: { detail: 'Analytics database is unavailable' } } })
      : defaultRoute(url),
  )
  render(<AnalyticsPage />)

  const alert = await screen.findByRole('alert')
  expect(alert).toHaveTextContent('Analytics database is unavailable')
  expect(screen.getByRole('button', { name: 'Export CSV' })).toBeDisabled()

  routeGet()
  fireEvent.click(screen.getByRole('button', { name: 'Retry' }))

  expect(await screen.findByTestId('kpi-total-calls')).toHaveTextContent('40')
  expect(screen.queryByRole('alert')).toBeNull()
})

it('falls back to a generic error message when the server gives no detail', async () => {
  mockGet.mockImplementation((url: string) =>
    url.startsWith('/v1/analytics/overview') || url === '/v1/analytics/calls'
      ? Promise.reject({ response: { status: 500, data: {} } })
      : defaultRoute(url),
  )
  render(<AnalyticsPage />)

  expect(await screen.findByText('Could not load analytics.')).toBeInTheDocument()
})

it('uses the network error message when there is no server response', async () => {
  mockGet.mockImplementation((url: string) =>
    url === '/v1/analytics/overview' || url === '/v1/analytics/calls'
      ? Promise.reject(new Error('Network Error'))
      : defaultRoute(url),
  )
  render(<AnalyticsPage />)

  expect(await screen.findByText('Network Error')).toBeInTheDocument()
})

it('shows an empty state and disables export when no calls were recorded', async () => {
  routeGet(emptyOverview, { by_date: {}, period_days: 30 })
  render(<AnalyticsPage />)

  expect(await screen.findByText('No calls were recorded in the last 30 days.')).toBeInTheDocument()
  expect(screen.queryByTestId('kpi-total-calls')).toBeNull()
  expect(screen.getByRole('button', { name: 'Export CSV' })).toBeDisabled()
})

it('ignores a stale response after the range changes', async () => {
  let resolveFirst: (value: unknown) => void = () => {}
  let firstCall = true
  mockGet.mockImplementation((url: string) => {
    if (firstCall && url === '/v1/analytics/overview') {
      firstCall = false
      return new Promise((resolve) => {
        resolveFirst = resolve
      })
    }
    if (url === '/v1/analytics/overview') return Promise.resolve({ data: { ...overview, total_calls: 90 } })
    if (url === '/v1/analytics/calls') return Promise.resolve({ data: calls })
    return defaultRoute(url)
  })
  render(<AnalyticsPage />)

  fireEvent.change(screen.getByLabelText('Date range'), { target: { value: '90' } })
  expect(await screen.findByTestId('kpi-total-calls')).toHaveTextContent('90')

  resolveFirst({ data: overview })
  await waitFor(() => expect(screen.getByTestId('kpi-total-calls')).toHaveTextContent('90'))
})

describe('caller sentiment card', () => {
  it('shows the positive share and the breakdown of scored and unscored calls', async () => {
    render(<AnalyticsPage />)

    expect(await screen.findByTestId('sentiment-positive-share')).toHaveTextContent('66.7%')
    const card = screen.getByText('Caller Sentiment').closest('div.bg-white') as HTMLElement
    expect(within(card).getByText('Positive')).toBeInTheDocument()
    expect(within(card).getByText('2 (50.0%)')).toBeInTheDocument()
    expect(within(card).getByText('Unscored')).toBeInTheDocument()
  })

  it('shows a loading message while the sentiment loads', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/analytics/sentiment' ? new Promise(() => {}) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    await screen.findByTestId('kpi-total-calls')
    expect(screen.getByText('Loading sentiment...')).toBeInTheDocument()
  })

  it('says so when no calls fall in the period', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/analytics/sentiment'
        ? Promise.resolve({ data: { ...sentiment, total_calls: 0, counts: { positive: 0, neutral: 0, negative: 0, unscored: 0 }, positive_share: 0 } })
        : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('No calls in this period.')).toBeInTheDocument()
  })

  it('reports a sentiment failure without hiding the KPI tiles', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/analytics/sentiment'
        ? rejectWith('Sentiment is unavailable right now')
        : url === '/v1/analytics/overview'
          ? Promise.resolve({ data: overview })
          : url === '/v1/analytics/calls'
            ? Promise.resolve({ data: calls })
            : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Sentiment is unavailable right now')).toBeInTheDocument()
    expect(screen.getByTestId('kpi-total-calls')).toHaveTextContent('40')
  })

  it('uses a generic message when the sentiment request has no server detail', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/analytics/sentiment' ? Promise.reject({}) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Could not load call sentiment.')).toBeInTheDocument()
  })
})

describe('pipeline forecast card', () => {
  it('shows the forecast for the first pipeline', async () => {
    render(<AnalyticsPage />)

    const summary = await screen.findByTestId('forecast-summary')
    expect(within(summary).getByText('3')).toBeInTheDocument()
    expect(within(summary).getByText('1,500.50 USD')).toBeInTheDocument()
    expect(within(summary).getByText('600.00 USD')).toBeInTheDocument()
    expect(within(summary).getByText('2 (900.00 USD)')).toBeInTheDocument()
    expect(within(summary).getByText('66.7%')).toBeInTheDocument()
    expect(within(summary).getByText('1 (200.00 USD)')).toBeInTheDocument()
    expect(mockGet).toHaveBeenCalledWith('/v1/deals/forecast', { params: { pipeline_id: 'p1' } })
  })

  it('reloads the forecast for the pipeline the user picks', async () => {
    render(<AnalyticsPage />)
    await screen.findByTestId('forecast-summary')

    fireEvent.change(screen.getByLabelText('Pipeline'), { target: { value: 'p2' } })

    await waitFor(() =>
      expect(mockGet).toHaveBeenCalledWith('/v1/deals/forecast', { params: { pipeline_id: 'p2' } }),
    )
  })

  it('says when there are not enough closed deals for a win rate', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/deals/forecast'
        ? Promise.resolve({ data: { ...forecast, win_rate_percent: null } })
        : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Not enough closed deals')).toBeInTheDocument()
  })

  it('shows an amount it cannot parse as it was returned', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/deals/forecast'
        ? Promise.resolve({ data: { ...forecast, open_amount: 'n/a' } })
        : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('n/a USD')).toBeInTheDocument()
  })

  it('shows a loading message while the forecast loads', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/deals/forecast' ? new Promise(() => {}) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Loading forecast...')).toBeInTheDocument()
  })

  it('shows the server message when the forecast needs a currency choice', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/deals/forecast'
        ? rejectWith('This pipeline has deals in several currencies (EUR, USD). Pass ?currency=')
        : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText(/several currencies/)).toBeInTheDocument()
    expect(screen.queryByTestId('forecast-summary')).not.toBeInTheDocument()
  })

  it('uses a generic message when the forecast request has no server detail', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/deals/forecast' ? Promise.reject({}) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Could not load the pipeline forecast.')).toBeInTheDocument()
  })

  it('invites the user to create a pipeline when none exist', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/pipelines' ? Promise.resolve({ data: [] }) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('Create a pipeline to see a deal forecast.')).toBeInTheDocument()
    expect(mockGet).not.toHaveBeenCalledWith('/v1/deals/forecast', expect.anything())
  })

  it('shows the pipeline loading state and then a pipeline load failure', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/pipelines' ? rejectWith('CRM is not enabled for this workspace') : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    expect(await screen.findByText('CRM is not enabled for this workspace')).toBeInTheDocument()
  })

  it('shows a loading message until the pipelines arrive', async () => {
    mockGet.mockImplementation((url: string) =>
      url === '/v1/pipelines' ? new Promise(() => {}) : defaultRoute(url),
    )
    render(<AnalyticsPage />)

    await screen.findByTestId('kpi-total-calls')
    expect(screen.getByText('Loading pipelines...')).toBeInTheDocument()
  })
})
