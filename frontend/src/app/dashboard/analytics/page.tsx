'use client'

import { ChangeEvent, ReactNode, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

interface OverviewData {
  total_calls: number
  answered_calls: number
  missed_calls: number
  answer_rate: number
  appointments_booked: number
  qualified_leads: number
  conversion_rate: number
  period_days: number
}

interface CallsDay {
  total: number
  answered: number
  missed: number
  average_duration: number
}

interface CallsData {
  by_date: Record<string, CallsDay>
  period_days: number
}

interface ReadyData {
  overview: OverviewData
  calls: CallsData
}

type LoadState =
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | ({ status: 'ready' } & ReadyData)

const RANGE_OPTIONS: { value: number; label: string }[] = [
  { value: 7, label: 'Last 7 days' },
  { value: 30, label: 'Last 30 days' },
  { value: 90, label: 'Last 90 days' },
  { value: 365, label: 'Last 365 days' },
]

const CSV_HEADER = 'date,total_calls,answered_calls,missed_calls'

function formatPercent(value: number): string {
  return `${value.toFixed(1)}%`
}

/** Builds the CSV from the per-day call counts and triggers a browser download. */
function downloadCallsCsv(calls: CallsData, days: number) {
  const rows = Object.keys(calls.by_date)
    .sort()
    .map((date) => {
      const day = calls.by_date[date]
      return [date, day.total, day.answered, day.missed].join(',')
    })
  const csv = [CSV_HEADER, ...rows].join('\n') + '\n'
  const url = URL.createObjectURL(new Blob([csv], { type: 'text/csv;charset=utf-8' }))
  const link = document.createElement('a')
  link.href = url
  link.download = `call-analytics-last-${days}-days.csv`
  document.body.appendChild(link)
  link.click()
  link.remove()
  URL.revokeObjectURL(url)
}

function CallsChart({ byDate }: { byDate: Record<string, CallsDay> }) {
  const dates = Object.keys(byDate).sort()
  if (dates.length === 0) {
    return <p className="text-gray-500 text-center py-8">No call activity to chart.</p>
  }
  const maxTotal = Math.max(1, ...dates.map((date) => byDate[date].total))

  return (
    <div className="flex items-end gap-1 h-64" role="list" aria-label="Calls per day">
      {dates.map((date) => {
        const day = byDate[date]
        const other = Math.max(0, day.total - day.answered - day.missed)
        const heightPct = (day.total / maxTotal) * 100
        return (
          <div
            key={date}
            role="listitem"
            aria-label={`${date}: ${day.total} calls, ${day.answered} answered, ${day.missed} missed`}
            title={`${date}: ${day.total} calls, ${day.answered} answered, ${day.missed} missed`}
            className="flex-1 min-w-[4px] flex flex-col justify-end h-full"
          >
            <div className="flex flex-col-reverse w-full rounded-t overflow-hidden" style={{ height: `${heightPct}%` }}>
              <div className="bg-green-500" style={{ height: `${(day.answered / Math.max(day.total, 1)) * 100}%` }} />
              <div className="bg-red-400" style={{ height: `${(day.missed / Math.max(day.total, 1)) * 100}%` }} />
              <div className="bg-gray-300" style={{ height: `${(other / Math.max(day.total, 1)) * 100}%` }} />
            </div>
          </div>
        )
      })}
    </div>
  )
}

function OutcomeBar({ label, count, total, colorClass }: { label: string; count: number; total: number; colorClass: string }) {
  const pct = total > 0 ? (count / total) * 100 : 0
  return (
    <div>
      <div className="flex justify-between text-sm text-gray-700 mb-1">
        <span>{label}</span>
        <span>
          {count} ({formatPercent(pct)})
        </span>
      </div>
      <div className="h-3 w-full rounded bg-gray-100 overflow-hidden">
        <div className={`h-full ${colorClass}`} style={{ width: `${pct}%` }} />
      </div>
    </div>
  )
}

interface SentimentData {
  period_days: number
  total_calls: number
  counts: { positive: number; neutral: number; negative: number; unscored: number }
  positive_share: number
}

interface PipelineSummary {
  id: string
  name: string
}

interface ForecastData {
  pipeline_id: string
  currency: string
  open_deals: number
  open_amount: string
  weighted_open_amount: string
  won_deals: number
  won_amount: string
  lost_deals: number
  lost_amount: string
  win_rate_percent: string | null
}

function formatMoney(amount: string, currency: string): string {
  const value = Number(amount)
  return Number.isFinite(value)
    ? `${value.toLocaleString(undefined, { minimumFractionDigits: 2, maximumFractionDigits: 2 })} ${currency}`
    : `${amount} ${currency}`
}

/** Call sentiment for the selected period, from the score stored on each call. */
function SentimentCard({ days }: { days: number }) {
  const [state, setState] = useState<
    { status: 'loading' } | { status: 'error'; message: string } | { status: 'ready'; data: SentimentData }
  >({ status: 'loading' })

  useEffect(() => {
    let active = true
    setState({ status: 'loading' })
    api
      .get<SentimentData>('/v1/analytics/sentiment', { params: { days } })
      .then((response) => {
        if (active) setState({ status: 'ready', data: response.data })
      })
      .catch((err: unknown) => {
        if (active) setState({ status: 'error', message: errorDetail(err, 'Could not load call sentiment.') })
      })
    return () => {
      active = false
    }
  }, [days])

  let body: ReactNode
  if (state.status === 'loading') {
    body = <p role="status" className="text-gray-600 py-6 text-center">Loading sentiment...</p>
  } else if (state.status === 'error') {
    body = <p role="alert" className="text-red-600 py-6 text-center">{state.message}</p>
  } else if (state.data.total_calls === 0) {
    body = <p className="text-gray-500 py-6 text-center">No calls in this period.</p>
  } else {
    const { counts, total_calls: total, positive_share: share } = state.data
    body = (
      <div className="space-y-4">
        <p className="text-sm text-gray-600">
          Positive share of scored calls: <span className="font-semibold text-gray-900" data-testid="sentiment-positive-share">{formatPercent(share)}</span>
        </p>
        <OutcomeBar label="Positive" count={counts.positive} total={total} colorClass="bg-green-500" />
        <OutcomeBar label="Neutral" count={counts.neutral} total={total} colorClass="bg-gray-400" />
        <OutcomeBar label="Negative" count={counts.negative} total={total} colorClass="bg-red-400" />
        <OutcomeBar label="Unscored" count={counts.unscored} total={total} colorClass="bg-gray-200" />
      </div>
    )
  }

  return (
    <Card className="bg-white">
      <CardHeader>
        <CardTitle>Caller Sentiment</CardTitle>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}

/** Pipeline forecast from the deals forecast endpoint, for one pipeline at a time. */
function PipelineForecastCard() {
  const [pipelines, setPipelines] = useState<PipelineSummary[] | null>(null)
  const [pipelinesError, setPipelinesError] = useState('')
  const [selectedId, setSelectedId] = useState('')
  const [forecast, setForecast] = useState<ForecastData | null>(null)
  const [forecastError, setForecastError] = useState('')
  const [forecastLoading, setForecastLoading] = useState(false)

  useEffect(() => {
    api
      .get<PipelineSummary[]>('/v1/pipelines')
      .then((response) => {
        const list = response.data || []
        setPipelines(list)
        setSelectedId((current) => current || list[0]?.id || '')
      })
      .catch((err: unknown) => {
        setPipelinesError(errorDetail(err, 'Could not load pipelines.'))
      })
  }, [])

  useEffect(() => {
    if (!selectedId) return
    let active = true
    setForecastLoading(true)
    setForecastError('')
    api
      .get<ForecastData>('/v1/deals/forecast', { params: { pipeline_id: selectedId } })
      .then((response) => {
        if (active) setForecast(response.data)
      })
      .catch((err: unknown) => {
        if (active) {
          setForecast(null)
          setForecastError(errorDetail(err, 'Could not load the pipeline forecast.'))
        }
      })
      .finally(() => {
        if (active) setForecastLoading(false)
      })
    return () => {
      active = false
    }
  }, [selectedId])

  let body: ReactNode
  if (pipelinesError) {
    body = <p role="alert" className="text-red-600 py-6 text-center">{pipelinesError}</p>
  } else if (pipelines === null) {
    body = <p role="status" className="text-gray-600 py-6 text-center">Loading pipelines...</p>
  } else if (pipelines.length === 0) {
    body = <p className="text-gray-500 py-6 text-center">Create a pipeline to see a deal forecast.</p>
  } else {
    body = (
      <div className="space-y-4">
        <div>
          <label htmlFor="forecast-pipeline" className="block text-sm font-medium text-gray-700 mb-1">
            Pipeline
          </label>
          <select
            id="forecast-pipeline"
            value={selectedId}
            onChange={(event) => setSelectedId(event.target.value)}
            className="h-10 w-full rounded-md border border-gray-300 bg-white px-3 text-sm"
          >
            {pipelines.map((pipeline) => (
              <option key={pipeline.id} value={pipeline.id}>
                {pipeline.name}
              </option>
            ))}
          </select>
        </div>
        {forecastLoading && <p role="status" className="text-gray-600">Loading forecast...</p>}
        {forecastError && <p role="alert" className="text-red-600">{forecastError}</p>}
        {forecast && !forecastLoading && (
          <dl className="grid grid-cols-2 gap-4 text-sm" data-testid="forecast-summary">
            <div>
              <dt className="text-gray-500">Open deals</dt>
              <dd className="text-xl font-semibold text-gray-900">{forecast.open_deals}</dd>
            </div>
            <div>
              <dt className="text-gray-500">Open value</dt>
              <dd className="text-xl font-semibold text-gray-900">{formatMoney(forecast.open_amount, forecast.currency)}</dd>
            </div>
            <div>
              <dt className="text-gray-500">Weighted forecast</dt>
              <dd className="text-xl font-semibold text-blue-600">{formatMoney(forecast.weighted_open_amount, forecast.currency)}</dd>
            </div>
            <div>
              <dt className="text-gray-500">Won</dt>
              <dd className="text-xl font-semibold text-green-600">
                {forecast.won_deals} ({formatMoney(forecast.won_amount, forecast.currency)})
              </dd>
            </div>
            <div>
              <dt className="text-gray-500">Win rate</dt>
              <dd className="text-xl font-semibold text-gray-900">
                {forecast.win_rate_percent === null ? 'Not enough closed deals' : formatPercent(Number(forecast.win_rate_percent))}
              </dd>
            </div>
            <div>
              <dt className="text-gray-500">Lost</dt>
              <dd className="text-xl font-semibold text-red-600">
                {forecast.lost_deals} ({formatMoney(forecast.lost_amount, forecast.currency)})
              </dd>
            </div>
          </dl>
        )}
      </div>
    )
  }

  return (
    <Card className="bg-white">
      <CardHeader>
        <CardTitle>Pipeline Forecast</CardTitle>
      </CardHeader>
      <CardContent>{body}</CardContent>
    </Card>
  )
}

export default function AnalyticsPage() {
  const [days, setDays] = useState(30)
  const [reloadKey, setReloadKey] = useState(0)
  const [state, setState] = useState<LoadState>({ status: 'loading' })

  useEffect(() => {
    let active = true
    setState({ status: 'loading' })
    Promise.all([
      api.get<OverviewData>('/v1/analytics/overview', { params: { days } }),
      api.get<CallsData>('/v1/analytics/calls', { params: { days } }),
    ])
      .then(([overview, calls]) => {
        if (active) setState({ status: 'ready', overview: overview.data, calls: calls.data })
      })
      .catch((err: unknown) => {
        if (active) setState({ status: 'error', message: errorDetail(err, 'Could not load analytics.') })
      })
    return () => {
      active = false
    }
  }, [days, reloadKey])

  const handleRangeChange = (event: ChangeEvent<HTMLSelectElement>) => {
    setDays(Number(event.target.value))
  }

  const hasCalls = state.status === 'ready' && state.overview.total_calls > 0

  let body: ReactNode
  if (state.status === 'loading') {
    body = (
      <p role="status" className="text-gray-600 py-12 text-center">
        Loading analytics...
      </p>
    )
  } else if (state.status === 'error') {
    body = (
      <Card role="alert" className="bg-white">
        <CardContent className="py-8 text-center space-y-4">
          <p className="text-red-600">{state.message}</p>
          <Button onClick={() => setReloadKey((key) => key + 1)}>Retry</Button>
        </CardContent>
      </Card>
    )
  } else if (!hasCalls) {
    body = (
      <Card className="bg-white">
        <CardContent className="py-12 text-center">
          <p className="text-gray-600">No calls were recorded in the last {days} days.</p>
        </CardContent>
      </Card>
    )
  } else {
    const { overview, calls } = state
    const other = Math.max(0, overview.total_calls - overview.answered_calls - overview.missed_calls)
    body = (
      <>
        <div className="grid grid-cols-1 md:grid-cols-2 lg:grid-cols-3 gap-6">
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Total Calls</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-gray-900" data-testid="kpi-total-calls">
                {overview.total_calls}
              </div>
            </CardContent>
          </Card>
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Answer Rate</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-green-600" data-testid="kpi-answer-rate">
                {formatPercent(overview.answer_rate)}
              </div>
            </CardContent>
          </Card>
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Missed Calls</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-red-600" data-testid="kpi-missed-calls">
                {overview.missed_calls}
              </div>
            </CardContent>
          </Card>
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Appointments Booked</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-blue-600" data-testid="kpi-appointments">
                {overview.appointments_booked}
              </div>
            </CardContent>
          </Card>
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Qualified Leads</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-purple-600" data-testid="kpi-qualified-leads">
                {overview.qualified_leads}
              </div>
            </CardContent>
          </Card>
          <Card className="bg-white">
            <CardHeader className="pb-2">
              <CardTitle className="text-sm font-medium text-gray-600">Conversion Rate</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="text-3xl font-bold text-gray-900" data-testid="kpi-conversion-rate">
                {formatPercent(overview.conversion_rate)}
              </div>
              <p className="text-sm text-gray-500 mt-1">Appointments per call</p>
            </CardContent>
          </Card>
        </div>

        <div className="grid grid-cols-1 lg:grid-cols-3 gap-6">
          <Card className="bg-white lg:col-span-2">
            <CardHeader>
              <CardTitle>Calls Over Time</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="flex gap-4 text-sm text-gray-600 mb-4">
                <span className="flex items-center gap-1">
                  <span className="inline-block h-3 w-3 rounded bg-green-500" /> Answered
                </span>
                <span className="flex items-center gap-1">
                  <span className="inline-block h-3 w-3 rounded bg-red-400" /> Missed
                </span>
                <span className="flex items-center gap-1">
                  <span className="inline-block h-3 w-3 rounded bg-gray-300" /> Other
                </span>
              </div>
              <CallsChart byDate={calls.by_date} />
            </CardContent>
          </Card>

          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Call Outcomes</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              <OutcomeBar label="Answered" count={overview.answered_calls} total={overview.total_calls} colorClass="bg-green-500" />
              <OutcomeBar label="Missed" count={overview.missed_calls} total={overview.total_calls} colorClass="bg-red-400" />
              <OutcomeBar label="Other" count={other} total={overview.total_calls} colorClass="bg-gray-400" />
            </CardContent>
          </Card>
        </div>
      </>
    )
  }

  return (
    <div className="space-y-8">
      <div className="flex flex-col md:flex-row md:items-end md:justify-between gap-4">
        <div>
          <h1 className="text-3xl font-bold text-gray-900">Analytics</h1>
          <p className="text-sm text-gray-500 mt-1">Call volume, outcomes and conversion for the selected period.</p>
        </div>
        <div className="flex items-end gap-3">
          <div>
            <label htmlFor="analytics-range" className="block text-sm font-medium text-gray-700 mb-1">
              Date range
            </label>
            <select
              id="analytics-range"
              value={days}
              onChange={handleRangeChange}
              className="h-10 rounded-md border border-gray-300 bg-white px-3 text-sm"
            >
              {RANGE_OPTIONS.map((option) => (
                <option key={option.value} value={option.value}>
                  {option.label}
                </option>
              ))}
            </select>
          </div>
          <Button
            variant="outline"
            disabled={!hasCalls}
            onClick={() => {
              if (state.status === 'ready') downloadCallsCsv(state.calls, days)
            }}
          >
            Export CSV
          </Button>
        </div>
      </div>

      {body}

      <div className="grid grid-cols-1 lg:grid-cols-2 gap-6">
        <SentimentCard days={days} />
        <PipelineForecastCard />
      </div>
    </div>
  )
}
