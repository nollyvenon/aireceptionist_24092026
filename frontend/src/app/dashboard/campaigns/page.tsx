'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Channel = 'sms' | 'email' | 'whatsapp'

type Campaign = {
  id: string
  name: string
  channel: Channel
  subject: string | null
  status: string
  segment: { tag?: string; lead_status?: string }
  recipients: Record<string, number>
  tracked_url?: string | null
  goal?: { type: string; target: number; achieved: number; met: boolean } | null
}

type Audience = { matched: number; eligible: number; blocked: Record<string, number> }

type Template = { id: string; name: string; channel: Channel; subject: string | null; body: string }

type CalendarItem = { id: string; name: string; channel: string; status: string; when: string }

const EMPTY_FORM = {
  name: '',
  channel: 'sms' as Channel,
  subject: '',
  body: '',
  tag: '',
  targetUrl: '',
  utmSource: '',
  utmMedium: '',
  utmCampaign: '',
  utmContent: '',
  goalType: '',
  goalTarget: '',
}

const GOAL_LABELS: Record<string, string> = { reply: 'replies', appointment: 'bookings' }

const isoDay = (offsetDays: number) => {
  const day = new Date()
  day.setDate(day.getDate() + offsetDays)
  return day.toISOString().slice(0, 10)
}

// Only the fields the person filled in are sent, so a plain campaign keeps the same request as before.
function buildCampaignBody(form: typeof EMPTY_FORM): Record<string, unknown> {
  const body: Record<string, unknown> = {
    name: form.name,
    channel: form.channel,
    body: form.body,
    segment: form.tag.trim() ? { tag: form.tag.trim() } : {},
  }
  if (form.channel === 'email') body.subject = form.subject
  if (form.targetUrl.trim()) body.target_url = form.targetUrl.trim()
  const utm: Record<string, string> = {
    utm_source: form.utmSource,
    utm_medium: form.utmMedium,
    utm_campaign: form.utmCampaign,
    utm_content: form.utmContent,
  }
  for (const [key, value] of Object.entries(utm)) {
    if (value.trim()) body[key] = value.trim()
  }
  if (form.goalType) {
    body.goal_type = form.goalType
    body.goal_target = Number(form.goalTarget)
  }
  return body
}

export default function CampaignsPage() {
  const { role } = useCurrentUser()
  const [campaigns, setCampaigns] = useState<Campaign[]>([])
  const [templates, setTemplates] = useState<Template[]>([])
  const [form, setForm] = useState(EMPTY_FORM)
  const [templateName, setTemplateName] = useState('')
  const [selectedTemplate, setSelectedTemplate] = useState('')
  const [brief, setBrief] = useState('')
  const [draftNote, setDraftNote] = useState('')
  const [calendarFrom, setCalendarFrom] = useState(isoDay(0))
  const [calendarTo, setCalendarTo] = useState(isoDay(13))
  const [calendar, setCalendar] = useState<CalendarItem[] | null>(null)
  const [audiences, setAudiences] = useState<Record<string, Audience>>({})
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    const response = await api.get('/v1/campaigns', { params: { page_size: 100 } })
    setCampaigns(response.data.items)
  }, [])

  const loadTemplates = useCallback(async () => {
    const response = await api.get('/v1/message-templates', { params: { page_size: 100 } })
    setTemplates(response.data.items)
  }, [])

  useEffect(() => {
    load().catch((err) => setError(errorDetail(err, 'Campaigns could not be loaded.')))
    loadTemplates().catch((err) => setError(errorDetail(err, 'Templates could not be loaded.')))
  }, [load, loadTemplates])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      await api.post('/v1/campaigns', buildCampaignBody(form))
      setForm(EMPTY_FORM)
      setDraftNote('')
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

  const applyTemplate = (id: string) => {
    setSelectedTemplate(id)
    const template = templates.find((item) => item.id === id)
    if (!template) return
    setForm((current) => ({
      ...current,
      name: current.name || template.name,
      channel: template.channel,
      subject: template.subject ?? '',
      body: template.body,
    }))
  }

  const saveTemplate = async () => {
    setError('')
    setMessage('')
    try {
      await api.post('/v1/message-templates', {
        name: templateName.trim(),
        channel: form.channel,
        subject: form.channel === 'email' ? form.subject : undefined,
        body: form.body,
      })
      setTemplateName('')
      setMessage('Template saved.')
      await loadTemplates()
    } catch (err) {
      setError(errorDetail(err, 'The template could not be saved.'))
    }
  }

  const deleteTemplate = async () => {
    setError('')
    setMessage('')
    try {
      await api.delete(`/v1/message-templates/${selectedTemplate}`)
      setSelectedTemplate('')
      setMessage('Template deleted.')
      await loadTemplates()
    } catch (err) {
      setError(errorDetail(err, 'The template could not be deleted.'))
    }
  }

  const draftWithAi = async () => {
    setError('')
    setMessage('')
    setDraftNote('')
    try {
      const response = await api.post('/v1/campaigns/drafts', { brief: brief.trim(), channel: form.channel })
      setForm((current) => ({ ...current, subject: response.data.subject ?? '', body: response.data.body }))
      setDraftNote(response.data.note)
    } catch (err) {
      setError(errorDetail(err, 'The AI draft could not be made.'))
    }
  }

  const showCalendar = async () => {
    setError('')
    try {
      const response = await api.get('/v1/campaigns/calendar', { params: { start: calendarFrom, end: calendarTo } })
      setCalendar(response.data.items)
    } catch (err) {
      setError(errorDetail(err, 'The calendar could not be loaded.'))
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[360px_1fr]">
      <div className="space-y-6">
        {canWrite(role) && (
        <Card>
          <CardHeader>
            <CardTitle>New campaign</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="space-y-3">
              <div>
                <Label htmlFor="campaign-template">Start from a template</Label>
                <select
                  id="campaign-template"
                  className="w-full rounded border p-2 text-sm"
                  value={selectedTemplate}
                  onChange={(e) => applyTemplate(e.target.value)}
                >
                  <option value="">No template</option>
                  {templates.map((template) => (
                    <option key={template.id} value={template.id}>
                      {template.name}
                    </option>
                  ))}
                </select>
                {selectedTemplate && (
                  <Button type="button" variant="outline" className="mt-2" onClick={deleteTemplate}>
                    Delete template
                  </Button>
                )}
              </div>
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
                  onChange={(e) => setForm({ ...form, channel: e.target.value as Channel })}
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
              <fieldset className="space-y-2 rounded border p-3">
                <legend className="px-1 text-sm font-medium">Tracking (optional)</legend>
                <div>
                  <Label htmlFor="campaign-target-url">Destination link</Label>
                  <Input
                    id="campaign-target-url"
                    placeholder="https://"
                    value={form.targetUrl}
                    onChange={(e) => setForm({ ...form, targetUrl: e.target.value })}
                  />
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <Label htmlFor="campaign-utm-source">UTM source</Label>
                    <Input id="campaign-utm-source" value={form.utmSource} onChange={(e) => setForm({ ...form, utmSource: e.target.value })} />
                  </div>
                  <div>
                    <Label htmlFor="campaign-utm-medium">UTM medium</Label>
                    <Input id="campaign-utm-medium" value={form.utmMedium} onChange={(e) => setForm({ ...form, utmMedium: e.target.value })} />
                  </div>
                  <div>
                    <Label htmlFor="campaign-utm-campaign">UTM campaign</Label>
                    <Input id="campaign-utm-campaign" value={form.utmCampaign} onChange={(e) => setForm({ ...form, utmCampaign: e.target.value })} />
                  </div>
                  <div>
                    <Label htmlFor="campaign-utm-content">UTM content</Label>
                    <Input id="campaign-utm-content" value={form.utmContent} onChange={(e) => setForm({ ...form, utmContent: e.target.value })} />
                  </div>
                </div>
                <div className="grid grid-cols-2 gap-2">
                  <div>
                    <Label htmlFor="campaign-goal-type">Conversion goal</Label>
                    <select
                      id="campaign-goal-type"
                      className="w-full rounded border p-2 text-sm"
                      value={form.goalType}
                      onChange={(e) => setForm({ ...form, goalType: e.target.value })}
                    >
                      <option value="">No goal</option>
                      <option value="reply">Replies</option>
                      <option value="appointment">Bookings</option>
                    </select>
                  </div>
                  <div>
                    <Label htmlFor="campaign-goal-target">Goal target</Label>
                    <Input
                      id="campaign-goal-target"
                      type="number"
                      min={1}
                      value={form.goalTarget}
                      onChange={(e) => setForm({ ...form, goalTarget: e.target.value })}
                    />
                  </div>
                </div>
              </fieldset>
              <Button type="submit">Save draft</Button>
            </form>
          </CardContent>
        </Card>
        )}

        {canWrite(role) && (
        <Card>
          <CardHeader>
            <CardTitle>Writing help</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div>
              <Label htmlFor="campaign-brief">AI brief (optional)</Label>
              <textarea
                id="campaign-brief"
                className="w-full rounded border p-2 text-sm"
                rows={2}
                value={brief}
                onChange={(e) => setBrief(e.target.value)}
              />
            </div>
            <Button type="button" variant="outline" onClick={draftWithAi} disabled={!brief.trim()}>
              Draft with AI
            </Button>
            {draftNote && <p role="status" className="text-xs text-gray-600">{draftNote}</p>}
            <div>
              <Label htmlFor="template-name">Template name</Label>
              <Input id="template-name" value={templateName} onChange={(e) => setTemplateName(e.target.value)} />
            </div>
            <Button type="button" variant="outline" onClick={saveTemplate} disabled={!templateName.trim() || !form.body.trim()}>
              Save as template
            </Button>
          </CardContent>
        </Card>
        )}
      </div>

      <div className="space-y-6">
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
                  {campaign.tracked_url && (
                    <p className="break-all text-xs text-gray-600">Tracked link: {campaign.tracked_url}</p>
                  )}
                  {campaign.goal && (
                    <p className="text-xs text-gray-600">
                      Goal: {campaign.goal.achieved} of {campaign.goal.target} {GOAL_LABELS[campaign.goal.type] ?? 'results'}
                      {campaign.goal.met ? ' (met)' : ''}
                    </p>
                  )}
                  <div className="flex flex-wrap gap-2">
                    {canWrite(role) && campaign.status === 'draft' && (
                      <>
                        <Button variant="outline" onClick={() => preview(campaign.id)}>Preview audience</Button>
                        <Button onClick={() => act(campaign.id, 'schedule', 'Campaign scheduled.')}>Schedule</Button>
                      </>
                    )}
                    {canWrite(role) && ['scheduled', 'running'].includes(campaign.status) && (
                      <Button variant="outline" onClick={() => act(campaign.id, 'pause', 'Campaign paused.')}>Pause</Button>
                    )}
                    {canWrite(role) && campaign.status === 'paused' && (
                      <Button variant="outline" onClick={() => act(campaign.id, 'resume', 'Campaign resumed.')}>Resume</Button>
                    )}
                    {canWrite(role) && ['draft', 'scheduled', 'running', 'paused'].includes(campaign.status) && (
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

        <Card>
          <CardHeader>
            <CardTitle>Calendar</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <div className="flex flex-wrap items-end gap-2">
              <div>
                <Label htmlFor="calendar-from">From</Label>
                <Input id="calendar-from" type="date" value={calendarFrom} onChange={(e) => setCalendarFrom(e.target.value)} />
              </div>
              <div>
                <Label htmlFor="calendar-to">To</Label>
                <Input id="calendar-to" type="date" value={calendarTo} onChange={(e) => setCalendarTo(e.target.value)} />
              </div>
              <Button type="button" variant="outline" onClick={showCalendar}>Show calendar</Button>
            </div>
            {calendar && calendar.length === 0 && <p className="text-sm text-gray-500">Nothing is scheduled in this range.</p>}
            {calendar && calendar.length > 0 && (
              <ul aria-label="Campaign calendar" className="space-y-1 text-sm">
                {calendar.map((item) => (
                  <li key={item.id}>
                    {new Date(item.when).toLocaleString()} · {item.name} · <span className="uppercase">{item.channel}</span> · {item.status}
                  </li>
                ))}
              </ul>
            )}
          </CardContent>
        </Card>
      </div>
    </div>
  )
}
