'use client'

import { useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { featureLabel, formatCents, formatDate, redirectTo, usageMeter } from '@/lib/billing'

type Subscription = {
  plan: string
  status: string
  billing_cycle_start: string | null
  billing_cycle_end: string | null
  amount_monthly?: number | null
  stripe_subscription_id?: string | null
  cancel_at_period_end?: boolean
}

type Usage = {
  plan: string
  period_start: string
  period_end: string
  calls_this_month: number
  calls_limit: number | null
  minutes_this_month: number
  minutes_limit: number | null
  seats_used: number
  seats_limit: number | null
  sms_sent: number
  sms_limit: number | null
  storage_gb: number
  storage_limit: number | null
}

type Plan = {
  key: string
  name: string
  monthly_price_cents: number
  currency: string
  calls_per_month: number | null
  minutes_per_month: number | null
  seats: number | null
  sms_per_month: number | null
  storage_gb: number | null
  features: string[]
  self_serve: boolean
  available: boolean
}

type Catalogue = { current_plan: string; billing_configured: boolean; plans: Plan[] }

type Invoice = {
  id: string
  number: string | null
  status: string
  currency: string
  amount_due_cents: number
  amount_paid_cents: number
  issued_at: string | null
  hosted_invoice_url: string | null
  invoice_pdf_url: string | null
}

type PlanChange = { status: string; new_plan: string; effective_at?: string | null }

const ACTIVE_STATUSES = ['active', 'trialing', 'past_due']

function planChangeMessage(change: PlanChange, planName: string, effectiveAt: string | null | undefined): string {
  switch (change.status) {
    case 'unchanged':
      return 'You are already on this plan.'
    case 'resumed':
      return `Your ${planName} subscription will continue. The cancellation has been removed.`
    case 'downgrade_scheduled':
      return `You will move to ${planName} at the end of this billing period on ${formatDate(effectiveAt)}.`
    case 'upgraded':
      return `Your plan is now ${planName}. Stripe prorates the change on your next invoice.`
    default:
      return `Your plan is now ${planName}.`
  }
}

export default function BillingPage() {
  const [subscription, setSubscription] = useState<Subscription | null>(null)
  const [usage, setUsage] = useState<Usage | null>(null)
  const [catalogue, setCatalogue] = useState<Catalogue | null>(null)
  const [invoices, setInvoices] = useState<Invoice[]>([])
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    const [current, meter, plans, bills] = await Promise.all([
      api.get('/v1/billing/subscription'),
      api.get('/v1/billing/usage'),
      api.get('/v1/billing/plans'),
      api.get('/v1/billing/invoices').catch(() => ({ data: [] })),
    ])
    setSubscription(current.data)
    setUsage(meter.data)
    setCatalogue(plans.data)
    setInvoices(bills.data)
  }, [])

  useEffect(() => {
    const outcome = new URLSearchParams(window.location.search).get('checkout')
    if (outcome === 'success') setMessage('Payment received. Your plan updates once Stripe confirms it.')
    if (outcome === 'cancelled') setMessage('Checkout was cancelled. Your plan has not changed.')
    load().catch((err) => setError(errorDetail(err, 'Billing could not be loaded.')))
  }, [load])

  const run = async (action: () => Promise<void>, failure: string) => {
    setBusy(true)
    setError('')
    setMessage('')
    try {
      await action()
    } catch (err) {
      setError(errorDetail(err, failure))
    } finally {
      setBusy(false)
    }
  }

  const choosePlan = (plan: Plan) =>
    run(async () => {
      if (subscription?.stripe_subscription_id && ACTIVE_STATUSES.includes(subscription.status)) {
        const { data } = await api.post<PlanChange>('/v1/billing/upgrade', null, { params: { new_plan: plan.key } })
        setMessage(planChangeMessage(data, plan.name, data.effective_at))
        await load()
        return
      }
      const { data } = await api.post<{ checkout_url: string }>('/v1/billing/checkout', { plan: plan.key })
      redirectTo(data.checkout_url)
    }, 'The plan could not be changed.')

  const cancel = () => {
    if (!window.confirm('Cancel your subscription? It stays active until the end of this billing period.')) return
    void run(async () => {
      const { data } = await api.post<{ status: string; effective_at?: string | null }>('/v1/billing/cancel')
      setMessage(
        data.status === 'cancel_scheduled'
          ? `Your subscription ends on ${formatDate(data.effective_at)}.`
          : 'Your subscription has been cancelled.'
      )
      await load()
    }, 'The subscription could not be cancelled.')
  }

  const openPortal = () =>
    run(async () => {
      const { data } = await api.post<{ portal_url: string }>('/v1/billing/portal')
      redirectTo(data.portal_url)
    }, 'The billing portal could not be opened.')

  if (!catalogue || !usage || !subscription) {
    return (
      <div className="space-y-6">
        <h1 className="text-2xl font-semibold text-white">Billing</h1>
        {error ? <p role="alert" className="text-sm text-red-400">{error}</p> : <p className="text-sm text-slate-400">Loading billing…</p>}
      </div>
    )
  }

  const currentKey = subscription.plan || usage.plan
  const currentPlan = catalogue.plans.find((plan) => plan.key === currentKey)
  const isPaid = currentKey !== 'starter'
  const canCancel = Boolean(subscription.stripe_subscription_id) && ACTIVE_STATUSES.includes(subscription.status) && !subscription.cancel_at_period_end
  const meters = [
    { label: 'Calls', used: usage.calls_this_month, limit: usage.calls_limit },
    { label: 'Call minutes', used: usage.minutes_this_month, limit: usage.minutes_limit },
    { label: 'Seats', used: usage.seats_used, limit: usage.seats_limit },
    { label: 'Texts sent', used: usage.sms_sent, limit: usage.sms_limit },
    { label: 'Storage (GB)', used: usage.storage_gb, limit: usage.storage_limit },
  ]

  return (
    <div className="space-y-6">
      <h1 className="text-2xl font-semibold text-white">Billing</h1>

      {!catalogue.billing_configured && (
        <p role="status" className="text-sm text-amber-300">
          Billing is not set up on this platform yet. Plans can be viewed, but they cannot be changed.
        </p>
      )}
      {message && <p role="status" className="text-sm text-slate-200">{message}</p>}
      {error && <p role="alert" className="text-sm text-red-400">{error}</p>}

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Current plan</CardTitle></CardHeader>
        <CardContent className="space-y-3 text-slate-200">
          <p>
            <span className="font-semibold text-white">{currentPlan?.name ?? currentKey}</span>
            {isPaid && subscription.amount_monthly != null && <span> · {formatCents(subscription.amount_monthly * 100, currentPlan?.currency ?? 'usd')} per month</span>}
            {!isPaid && <span> · Free</span>}
          </p>
          {subscription.billing_cycle_end && (
            <p className="text-sm text-slate-400">
              {subscription.cancel_at_period_end ? 'Ends on' : 'Renews on'} {formatDate(subscription.billing_cycle_end)}
            </p>
          )}
          <div className="flex flex-wrap gap-2">
            {catalogue.billing_configured && isPaid && (
              <Button variant="outline" onClick={openPortal} disabled={busy}>Manage payment method and invoices</Button>
            )}
            {canCancel && (
              <Button variant="outline" onClick={cancel} disabled={busy}>Cancel subscription</Button>
            )}
          </div>
        </CardContent>
      </Card>

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Usage this period</CardTitle></CardHeader>
        <CardContent className="space-y-4">
          {meters.map((item) => {
            const meter = usageMeter(item.used, item.limit)
            return (
              <div key={item.label} className="space-y-1">
                <div className="flex justify-between text-sm text-slate-200">
                  <span>{item.label}</span>
                  <span>{meter.unlimited ? `${item.used} · unlimited` : `${item.used} of ${meter.limit}`}</span>
                </div>
                <div
                  role="progressbar"
                  aria-label={item.label}
                  aria-valuemin={0}
                  aria-valuemax={100}
                  aria-valuenow={meter.percent}
                  className="h-2 w-full rounded bg-slate-700"
                >
                  <div className="h-2 rounded bg-sky-500" style={{ width: `${meter.percent}%` }} />
                </div>
              </div>
            )
          })}
        </CardContent>
      </Card>

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Plans</CardTitle></CardHeader>
        <CardContent>
          <div className="grid gap-4 md:grid-cols-2 xl:grid-cols-4">
            {catalogue.plans.map((plan) => {
              const isCurrent = plan.key === currentKey
              const limit = (value: number | null) => (value === null ? 'Unlimited' : value.toLocaleString('en-US'))
              return (
                <div key={plan.key} className="flex flex-col gap-3 rounded-lg border border-slate-700 p-4 text-slate-200">
                  <h3 className="text-lg font-semibold text-white">{plan.name}</h3>
                  <p>{plan.monthly_price_cents === 0 ? 'Free' : `${formatCents(plan.monthly_price_cents, plan.currency)} / month`}</p>
                  <ul className="space-y-1 text-sm">
                    <li>Calls per month: {limit(plan.calls_per_month)}</li>
                    <li>Call minutes per month: {limit(plan.minutes_per_month)}</li>
                    <li>Seats: {limit(plan.seats)}</li>
                  </ul>
                  <ul className="space-y-1 text-sm text-slate-400">
                    {plan.features.length === 0 && <li>Inbound calls</li>}
                    {plan.features.map((feature) => <li key={feature}>{featureLabel(feature)}</li>)}
                  </ul>
                  {isCurrent ? (
                    <Button variant="outline" disabled>Current plan</Button>
                  ) : !plan.self_serve ? (
                    <Button variant="outline" onClick={() => choosePlan(plan)} disabled={busy}>
                      Switch to {plan.name}
                    </Button>
                  ) : !plan.available ? (
                    <Button variant="outline" disabled>Not available yet</Button>
                  ) : (
                    <Button onClick={() => choosePlan(plan)} disabled={busy}>Choose {plan.name}</Button>
                  )}
                </div>
              )
            })}
          </div>
        </CardContent>
      </Card>

      <Card className="bg-slate-800 border-slate-700">
        <CardHeader><CardTitle className="text-white">Invoices</CardTitle></CardHeader>
        <CardContent>
          {invoices.length === 0 && <p className="text-sm text-slate-400">No invoices yet.</p>}
          <ul className="divide-y divide-slate-700">
            {invoices.map((invoice) => (
              <li key={invoice.id} className="flex flex-wrap items-center justify-between gap-2 py-3 text-slate-200">
                <span>{invoice.number ?? 'Invoice'} · {formatDate(invoice.issued_at)} · {invoice.status}</span>
                <span className="flex items-center gap-3">
                  <span>{formatCents(invoice.amount_due_cents, invoice.currency)}</span>
                  {invoice.hosted_invoice_url && (
                    <a href={invoice.hosted_invoice_url} target="_blank" rel="noopener noreferrer" className="text-sky-400 underline">
                      View
                    </a>
                  )}
                </span>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>
    </div>
  )
}
