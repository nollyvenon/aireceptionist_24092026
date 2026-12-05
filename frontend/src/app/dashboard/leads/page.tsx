'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { NextActionsPanel } from '@/components/copilot/next-actions-panel'
import { isFeatureEnabled } from '@/lib/features'

const STATUSES = ['new', 'contacted', 'qualified', 'unqualified', 'junk'] as const

type ScoreFactor = { rule: string; points: number }
type Lead = {
  id: string
  first_name: string
  last_name: string | null
  email: string | null
  company_name: string | null
  status: string
  effective_score: number
  score_factors: ScoreFactor[]
  contact_id: string | null
}

const EMPTY_FORM = { first_name: '', email: '', phone: '', company_name: '', source: '' }

export default function LeadsPage() {
  const [leads, setLeads] = useState<Lead[]>([])
  const [form, setForm] = useState(EMPTY_FORM)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [copilotLeadId, setCopilotLeadId] = useState<string | null>(null)
  const copilotEnabled = isFeatureEnabled('copilot')

  const load = useCallback(async () => {
    const response = await api.get('/v1/leads', { params: { page_size: 100 } })
    setLeads(response.data.items)
  }, [])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'Leads could not be loaded.')))
  }, [load])

  const update = (field: keyof typeof EMPTY_FORM) => (e: React.ChangeEvent<HTMLInputElement>) =>
    setForm({ ...form, [field]: e.target.value })

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      const body = Object.fromEntries(Object.entries(form).filter(([, value]) => value.trim() !== ''))
      await api.post('/v1/leads', body)
      setForm(EMPTY_FORM)
      setMessage('Lead saved and scored.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The lead could not be saved.'))
    }
  }

  const changeStatus = async (id: string, status: string) => {
    setError('')
    try {
      await api.patch(`/v1/leads/${id}`, { status })
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The status could not be changed.'))
    }
  }

  const convert = async (id: string) => {
    setError('')
    setMessage('')
    try {
      await api.post(`/v1/leads/${id}/convert`)
      setMessage('Lead converted into a contact.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The lead could not be converted.'))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-gray-900">Leads</h1>

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Add a lead</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={create} className="grid gap-3 md:grid-cols-3">
            <div className="space-y-2">
              <Label htmlFor="lead-first-name">First name</Label>
              <Input id="lead-first-name" value={form.first_name} onChange={update('first_name')} required />
            </div>
            <div className="space-y-2">
              <Label htmlFor="lead-email">Email</Label>
              <Input id="lead-email" type="email" value={form.email} onChange={update('email')} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="lead-phone">Phone</Label>
              <Input id="lead-phone" value={form.phone} onChange={update('phone')} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="lead-company">Company</Label>
              <Input id="lead-company" value={form.company_name} onChange={update('company_name')} />
            </div>
            <div className="space-y-2">
              <Label htmlFor="lead-source">Source</Label>
              <Input id="lead-source" value={form.source} onChange={update('source')} placeholder="referral, website_form, ..." />
            </div>
            <div className="flex items-end">
              <Button type="submit">Save lead</Button>
            </div>
          </form>
          {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
          {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
        </CardContent>
      </Card>

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Leads by score</CardTitle>
        </CardHeader>
        <CardContent>
          {leads.length === 0 ? (
            <p className="py-8 text-center text-gray-500">No leads yet</p>
          ) : (
            <ul className="divide-y">
              {leads.map((lead) => (
                <li key={lead.id} className="flex flex-wrap items-center justify-between gap-4 py-4">
                  <div>
                    <p className="font-medium text-gray-900">
                      {lead.first_name} {lead.last_name ?? ''}
                      <span className="ml-3 text-sm text-gray-500">Score {lead.effective_score}</span>
                    </p>
                    <p className="text-sm text-gray-600">{[lead.email, lead.company_name].filter(Boolean).join(' · ') || 'No contact details'}</p>
                    {lead.score_factors.length > 0 && (
                      <p className="text-xs text-gray-500">Why: {lead.score_factors.map((f) => `${f.rule} (+${f.points})`).join(', ')}</p>
                    )}
                  </div>
                  <div className="flex items-center gap-3">
                    {lead.status === 'converted' ? (
                      <span className="text-sm text-green-700">Converted</span>
                    ) : (
                      <>
                        <Label htmlFor={`status-${lead.id}`} className="sr-only">
                          Status for {lead.first_name}
                        </Label>
                        <select
                          id={`status-${lead.id}`}
                          aria-label={`Status for ${lead.first_name}`}
                          className="rounded-md border px-2 py-1 text-sm"
                          value={lead.status}
                          onChange={(e) => changeStatus(lead.id, e.target.value)}
                        >
                          {lead.status === 'converted' && <option value="converted">converted</option>}
                          {STATUSES.map((status) => (
                            <option key={status} value={status}>
                              {status}
                            </option>
                          ))}
                        </select>
                        <Button type="button" variant="outline" onClick={() => convert(lead.id)}>
                          Convert
                        </Button>
                        {copilotEnabled && (
                          <Button
                            type="button"
                            variant="outline"
                            aria-label={`Suggest next steps for ${lead.first_name}`}
                            onClick={() => setCopilotLeadId(lead.id)}
                          >
                            Next steps
                          </Button>
                        )}
                      </>
                    )}
                  </div>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>

      {copilotEnabled && copilotLeadId && <NextActionsPanel key={copilotLeadId} kind="leads" id={copilotLeadId} />}
    </div>
  )
}
