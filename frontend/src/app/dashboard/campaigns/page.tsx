'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

type Campaign = {
  id: string
  name: string
  channel: 'sms' | 'email' | 'whatsapp'
  subject: string | null
  status: string
  segment: { tag?: string; lead_status?: string }
  recipients: Record<string, number>
}

type Audience = { matched: number; eligible: number; blocked: Record<string, number> }

const EMPTY_FORM = { name: '', channel: 'sms' as Campaign['channel'], subject: '', body: '', tag: '' }

export default function CampaignsPage() {
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [form, setForm] = useState(EMPTY_FORM)
  const [audiences, setAudiences] = useState<Record<string, Audience>>({})
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const response = await api.get('/v1/campaigns', { params: { page_size: 100 } })
    setCampaigns(response.data.items)
  }, [])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'Campaigns could not be loaded.')))
  }, [load])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    const segment = form.tag.trim() ? { tag: form.tag.trim() } : {}
    const body: Record<string, unknown> = {
      name: form.name,
      channel: form.channel,
      body: form.body,
      segment,
    }
    if (form.channel === 'email') body.subject = form.subject
    try {
      await api.post('/v1/campaigns', body)
      setForm(EMPTY_FORM)
      setMessage('Campaign saved as a draft.')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The campaign could not be saved.'))
    }
  }

  const act = async (id: string, action: 'schedule' | 'pause' | 'resume' | 'cancel', success: string) => {
    setError('')
    setMessage('')
    try {
      await api.post(`/v1/campaigns/${id}/${action}`, action === 'schedule' ? {} : undefined)
      setMessage(success)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The campaign could not be changed.'))
    }
  }

  const preview = async (id: string) => {
    setError('')
    try {
      const response = await api.get(`/v1/campaigns/${id}/audience`)
      setAudiences((current) => ({ ...current, [id]: response.data }))
    } catch (err) {
      setError(errorDetail(err, 'The audience could not be previewed.'))
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
      <Card>
        <CardHeader>
          <CardTitle>New campaign</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={create} className="space-y-3">
            <div>
              <Label htmlFor="campaign-name">Name</Label>
              <Input id="campaign-name" value={form.name} onChange={(e) => setForm({ ...form, name: e.target.value })} required />
            </div>
            <div>
              <Label htmlFor="campaign-channel">Channel</Label>
              <select
                id="campaign-channel"
                className="w-full rounded border p-2 text-sm"
                value={form.channel}
                onChange={(e) => setForm({ ...form, channel: e.target.value as Campaign['channel'] })}
              >
                <option value="sms">Text message</option>
                <option value="email">Email</option>
                <option value="whatsapp">WhatsApp</option>
              </select>
            </div>
            {form.channel === 'email' && (
              <div>
                <Label htmlFor="campaign-subject">Subject</Label>
                <Input id="campaign-subject" value={form.subject} onChange={(e) => setForm({ ...form, subject: e.target.value })} required />
              </div>
            )}
            <div>
              <Label htmlFor="campaign-tag">Segment tag (optional)</Label>
              <Input id="campaign-tag" value={form.tag} onChange={(e) => setForm({ ...form, tag: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="campaign-body">Message</Label>
              <textarea
                id="campaign-body"
                className="w-full rounded border p-2 text-sm"
                rows={4}
                value={form.body}
                onChange={(e) => setForm({ ...form, body: e.target.value })}
                required
              />
            </div>
            <Button type="submit">Save draft</Button>
          </form>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Campaigns</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          {message && <p role="status" className="text-sm text-green-700">{message}</p>}
          {campaigns.length === 0 && <p className="text-sm text-gray-500">No campaigns yet.</p>}
          {campaigns.map((campaign) => {
            const audience = audiences[campaign.id]
            return (
              <div key={campaign.id} className="rounded border p-3 space-y-2">
                <div className="flex flex-wrap items-center gap-2">
                  <span className="font-medium">{campaign.name}</span>
                  <span className="text-xs uppercase text-gray-500">{campaign.channel}</span>
                  <span className="text-xs text-gray-500">{campaign.status}</span>
                </div>
                <p className="text-xs text-gray-500">
                  Sent {campaign.recipients.sent} · Skipped {campaign.recipients.skipped} · Failed {campaign.recipients.failed} · Pending {campaign.recipients.pending}
                </p>
                <div className="flex flex-wrap gap-2">
                  {campaign.status === 'draft' && (
                    <>
                      <Button variant="outline" onClick={() => preview(campaign.id)}>Preview audience</Button>
                      <Button onClick={() => act(campaign.id, 'schedule', 'Campaign scheduled.')}>Schedule</Button>
                    </>
                  )}
                  {['scheduled', 'running'].includes(campaign.status) && (
                    <Button variant="outline" onClick={() => act(campaign.id, 'pause', 'Campaign paused.')}>Pause</Button>
                  )}
                  {campaign.status === 'paused' && (
                    <Button variant="outline" onClick={() => act(campaign.id, 'resume', 'Campaign resumed.')}>Resume</Button>
                  )}
                  {['draft', 'scheduled', 'running', 'paused'].includes(campaign.status) && (
                    <Button variant="outline" onClick={() => act(campaign.id, 'cancel', 'Campaign cancelled.')}>Cancel</Button>
                  )}
                </div>
                {audience && (
                  <div className="text-sm" aria-label={`Audience for ${campaign.name}`}>
                    <p>{audience.eligible} of {audience.matched} contacts can be reached.</p>
                    <ul className="list-disc pl-5 text-xs text-gray-600">
                      {Object.entries(audience.blocked).map(([reason, count]) => (
                        <li key={reason}>{count} skipped: {reason}</li>
                      ))}
                    </ul>
                  </div>
                )}
              </div>
            )
          })}
        </CardContent>
      </Card>
    </div>
  )
}
