'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { NextActionsPanel } from '@/components/copilot/next-actions-panel'
import { isFeatureEnabled } from '@/lib/features'

type Stage = { key: string; name: string; probability: number }
type Pipeline = { id: string; name: string; stages: Stage[] }
type Deal = {
  id: string
  title: string
  stage_key: string
  amount: string | null
  currency: string
  status: string
  probability: number
}
type Forecast = {
  currency: string
  open_deals: number
  open_amount: string
  weighted_open_amount: string
  won_amount: string
  lost_amount: string
  win_rate_percent: string | null
}

export default function PipelinePage() {
  const [pipelines, setPipelines] = useState<Pipeline[]>([])
  const [pipelineId, setPipelineId] = useState('')
  const [deals, setDeals] = useState<Deal[]>([])
  const [forecast, setForecast] = useState<Forecast | null>(null)
  const [title, setTitle] = useState('')
  const [amount, setAmount] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [copilotDealId, setCopilotDealId] = useState<string | null>(null)
  const copilotEnabled = isFeatureEnabled('copilot')

  const pipeline = pipelines.find((p) => p.id === pipelineId) ?? null

  const loadPipelineData = useCallback(async (id: string) => {
    const [dealList, figures] = await Promise.all([
      api.get('/v1/deals', { params: { pipeline_id: id, status: 'open', page_size: 100 } }),
      api.get('/v1/deals/forecast', { params: { pipeline_id: id } }),
    ])
    setDeals(dealList.data.items)
    setForecast(figures.data)
  }, [])

  const loadAll = useCallback(async () => {
    const response = await api.get('/v1/pipelines')
    setPipelines(response.data)
    const first = response.data[0]?.id ?? ''
    setPipelineId((current) => current || first)
    return first
  }, [])

  useEffect(() => {
    loadAll().catch((err) => setError(errorDetail(err, 'The pipeline could not be loaded.')))
  }, [loadAll])

  useEffect(() => {
    if (!pipelineId) return
    loadPipelineData(pipelineId).catch((err) => setError(errorDetail(err, 'The forecast could not be loaded.')))
  }, [pipelineId, loadPipelineData])

  const createDefaultPipeline = async () => {
    setError('')
    try {
      const response = await api.post('/v1/pipelines', { name: 'Sales' })
      setPipelines([response.data])
      setPipelineId(response.data.id)
    } catch (err) {
      setError(errorDetail(err, 'The pipeline could not be created.'))
    }
  }

  const createDeal = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      const body: Record<string, string> = { pipeline_id: pipelineId, title }
      if (amount.trim()) body.amount = amount.trim()
      await api.post('/v1/deals', body)
      setTitle('')
      setAmount('')
      setMessage('Deal added.')
      await loadPipelineData(pipelineId)
    } catch (err) {
      setError(errorDetail(err, 'The deal could not be saved.'))
    }
  }

  const moveDeal = async (id: string, stageKey: string) => {
    setError('')
    try {
      await api.post(`/v1/deals/${id}/stage`, { stage_key: stageKey })
      await loadPipelineData(pipelineId)
    } catch (err) {
      setError(errorDetail(err, 'The deal could not be moved.'))
    }
  }

  const close = async (id: string, outcome: 'won' | 'lost') => {
    setError('')
    try {
      if (outcome === 'won') {
        await api.post(`/v1/deals/${id}/won`)
      } else {
        const reason = window.prompt('Why was the deal lost?')?.trim()
        if (!reason) return
        await api.post(`/v1/deals/${id}/lost`, { reason })
      }
      await loadPipelineData(pipelineId)
    } catch (err) {
      setError(errorDetail(err, 'The deal could not be closed.'))
    }
  }

  if (pipelines.length === 0) {
    return (
      <div className="space-y-4">
        <h1 className="text-3xl font-bold text-gray-900">Pipeline</h1>
        <Card className="bg-white">
          <CardContent className="space-y-4 pt-6">
            <p className="text-gray-700">Create a sales pipeline to start tracking deals.</p>
            <Button onClick={createDefaultPipeline}>Create sales pipeline</Button>
            {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      </div>
    )
  }

  return (
    <div className="space-y-6">
      <div className="flex flex-wrap items-end justify-between gap-4">
        <h1 className="text-3xl font-bold text-gray-900">Pipeline</h1>
        <div className="space-y-2">
          <Label htmlFor="pipeline-select">Pipeline</Label>
          <select
            id="pipeline-select"
            className="rounded-md border px-3 py-2"
            value={pipelineId}
            onChange={(e) => setPipelineId(e.target.value)}
          >
            {pipelines.map((p) => (
              <option key={p.id} value={p.id}>
                {p.name}
              </option>
            ))}
          </select>
        </div>
      </div>

      {forecast && (
        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Forecast ({forecast.currency})</CardTitle>
          </CardHeader>
          <CardContent className="grid gap-4 md:grid-cols-4">
            <div>
              <p className="text-sm text-gray-500">Open pipeline</p>
              <p className="text-xl font-semibold">{forecast.open_amount}</p>
            </div>
            <div>
              <p className="text-sm text-gray-500">Weighted forecast</p>
              <p className="text-xl font-semibold">{forecast.weighted_open_amount}</p>
            </div>
            <div>
              <p className="text-sm text-gray-500">Won</p>
              <p className="text-xl font-semibold">{forecast.won_amount}</p>
            </div>
            <div>
              <p className="text-sm text-gray-500">Win rate</p>
              <p className="text-xl font-semibold">{forecast.win_rate_percent ? `${forecast.win_rate_percent}%` : '—'}</p>
            </div>
          </CardContent>
        </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Add a deal</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={createDeal} className="flex flex-wrap items-end gap-3">
            <div className="space-y-2">
              <Label htmlFor="deal-title">Deal name</Label>
              <Input id="deal-title" value={title} onChange={(e) => setTitle(e.target.value)} required />
            </div>
            <div className="space-y-2">
              <Label htmlFor="deal-amount">Amount</Label>
              <Input id="deal-amount" inputMode="decimal" value={amount} onChange={(e) => setAmount(e.target.value)} />
            </div>
            <Button type="submit">Add deal</Button>
          </form>
          {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
          {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
        </CardContent>
      </Card>

      <div className="grid gap-4 md:grid-cols-4">
        {(pipeline?.stages ?? []).map((stage) => {
          const inStage = deals.filter((d) => d.stage_key === stage.key)
          return (
            <section key={stage.key} aria-label={`Stage ${stage.name}`} className="rounded-lg bg-slate-100 p-3">
              <h2 className="mb-3 font-semibold text-gray-800">
                {stage.name} <span className="text-sm text-gray-500">({stage.probability}%)</span>
              </h2>
              <ul className="space-y-3">
                {inStage.map((deal) => (
                  <li key={deal.id} className="rounded-md bg-white p-3 shadow-sm">
                    <p className="font-medium text-gray-900">{deal.title}</p>
                    <p className="text-sm text-gray-600">{deal.amount ? `${deal.amount} ${deal.currency}` : 'No amount'}</p>
                    <Label htmlFor={`move-${deal.id}`} className="mt-2 block text-xs text-gray-500">
                      Move {deal.title}
                    </Label>
                    <select
                      id={`move-${deal.id}`}
                      className="mt-1 w-full rounded border px-2 py-1 text-sm"
                      value={deal.stage_key}
                      onChange={(e) => moveDeal(deal.id, e.target.value)}
                    >
                      {(pipeline?.stages ?? []).map((s) => (
                        <option key={s.key} value={s.key}>
                          {s.name}
                        </option>
                      ))}
                    </select>
                    <div className="mt-2 flex gap-2">
                      <Button type="button" variant="outline" onClick={() => close(deal.id, 'won')}>
                        Won
                      </Button>
                      <Button type="button" variant="outline" onClick={() => close(deal.id, 'lost')}>
                        Lost
                      </Button>
                      {copilotEnabled && (
                        <Button
                          type="button"
                          variant="outline"
                          aria-label={`Suggest next steps for ${deal.title}`}
                          onClick={() => setCopilotDealId(deal.id)}
                        >
                          Next steps
                        </Button>
                      )}
                    </div>
                  </li>
                ))}
              </ul>
            </section>
          )
        })}
      </div>

      {copilotEnabled && copilotDealId && <NextActionsPanel key={copilotDealId} kind="deals" id={copilotDealId} />}
    </div>
  )
}
