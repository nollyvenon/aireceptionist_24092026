'use client'

import { useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, formatTimestamp, Plan, TenantDetail, UsageSummary } from '@/lib/admin'

const MIN_REASON_LENGTH = 3

function limitText(used: number, limit: number | null): string {
  return limit === null ? `${used} (no limit recorded for this plan)` : `${used} of ${limit}`
}

function usageRows(usage: UsageSummary): { label: string; value: string }[] {
  return [
    { label: 'Calls this month', value: limitText(usage.calls_this_month, usage.calls_limit) },
    { label: 'SMS sent this month', value: limitText(usage.sms_sent_this_month, usage.sms_limit) },
    { label: 'Active seats', value: limitText(usage.active_seats, usage.seat_limit) },
    { label: 'Phone numbers', value: String(usage.phone_numbers) },
  ]
}

export default function TenantDetailPage({ params }: { params: { id: string } }) {
  const tenantId = params.id
  const [tenant, setTenant] = useState<TenantDetail | null>(null)
  const [plans, setPlans] = useState<Plan[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [busy, setBusy] = useState(false)
  const [reason, setReason] = useState('')
  const [planChoice, setPlanChoice] = useState('')

  const load = useCallback(async () => {
    setError('')
    try {
      const [detail, catalogue] = await Promise.all([adminApi.getTenant(tenantId), adminApi.listPlans(false)])
      setTenant(detail)
      setPlans(catalogue)
      setPlanChoice(current => current || detail.plan)
    } catch (err) {
      setError(errorDetail(err, 'The tenant could not be loaded.'))
    }
  }, [tenantId])

  useEffect(() => {
    load()
  }, [load])

  const run = async (action: () => Promise<unknown>, success: string, failure: string) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await action()
      setNotice(success)
      await load()
    } catch (err) {
      setError(errorDetail(err, failure))
    } finally {
      setBusy(false)
    }
  }

  if (!tenant) {
    return (
      <div className="space-y-4">
        <Link href="/admin/tenants" className="text-sm text-blue-700 underline">Back to tenants</Link>
        {error ? <p role="alert" className="text-sm text-red-600">{error}</p> : <p className="text-sm text-gray-600">Loading…</p>}
      </div>
    )
  }

  const planOptions = plans.filter(plan => plan.is_active && plan.code !== tenant.plan)

  return (
    <div className="space-y-6">
      <div>
        <Link href="/admin/tenants" className="text-sm text-blue-700 underline">Back to tenants</Link>
        <h1 className="mt-2 text-2xl font-bold text-gray-900">{tenant.name}</h1>
        <p className="text-sm text-gray-600">
          {tenant.slug} · {tenant.email} · created {formatTimestamp(tenant.created_at)}
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}

      <div className="grid gap-6 md:grid-cols-2">
        <Card>
          <CardHeader>
            <CardTitle>Status</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            {tenant.is_active ? (
              <p className="text-sm">
                <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">Active</span>
              </p>
            ) : (
              <div className="space-y-1 text-sm">
                <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-800">Suspended</span>
                <p>Reason: {tenant.suspension_reason}</p>
                <p>Since: {formatTimestamp(tenant.suspended_at)}</p>
              </div>
            )}
            {tenant.is_active ? (
              <form
                className="space-y-2"
                onSubmit={e => {
                  e.preventDefault()
                  run(
                    () => adminApi.suspendTenant(tenant.id, reason.trim()),
                    `${tenant.name} is suspended.`,
                    'The tenant could not be suspended.',
                  )
                }}
              >
                <Label htmlFor="suspend-reason">Reason for suspension</Label>
                <Input id="suspend-reason" value={reason} onChange={e => setReason(e.target.value)} maxLength={500} />
                <Button
                  type="submit"
                  className="bg-red-600 text-white hover:bg-red-700"
                  disabled={busy || reason.trim().length < MIN_REASON_LENGTH}
                >
                  Suspend tenant
                </Button>
              </form>
            ) : (
              <Button
                type="button"
                className="bg-green-600 text-white hover:bg-green-700"
                disabled={busy}
                onClick={() =>
                  run(
                    () => adminApi.reactivateTenant(tenant.id),
                    `${tenant.name} is active again.`,
                    'The tenant could not be reactivated.',
                  )
                }
              >
                Reactivate tenant
              </Button>
            )}
          </CardContent>
        </Card>

        <Card>
          <CardHeader>
            <CardTitle>Plan</CardTitle>
          </CardHeader>
          <CardContent className="space-y-3">
            <p className="text-sm">Current plan: <strong>{tenant.plan}</strong></p>
            <form
              className="space-y-2"
              onSubmit={e => {
                e.preventDefault()
                run(
                  () => adminApi.changeTenantPlan(tenant.id, planChoice),
                  `${tenant.name} moved to ${planChoice}.`,
                  'The plan could not be changed.',
                )
              }}
            >
              <Label htmlFor="plan-select">Move to plan</Label>
              <select
                id="plan-select"
                className="block h-10 w-full rounded-md border border-gray-300 px-3 text-sm"
                value={planChoice}
                onChange={e => setPlanChoice(e.target.value)}
              >
                <option value={tenant.plan}>{tenant.plan} (current)</option>
                {planOptions.map(plan => (
                  <option key={plan.code} value={plan.code}>{plan.name} ({plan.code})</option>
                ))}
              </select>
              <Button type="submit" disabled={busy || planChoice === tenant.plan}>Change plan</Button>
            </form>
          </CardContent>
        </Card>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Usage this month</CardTitle>
        </CardHeader>
        <CardContent>
          <dl className="grid gap-4 sm:grid-cols-2 lg:grid-cols-4">
            {usageRows(tenant.usage).map(row => (
              <div key={row.label}>
                <dt className="text-xs uppercase tracking-wide text-gray-500">{row.label}</dt>
                <dd className="text-lg font-semibold text-gray-900">{row.value}</dd>
              </div>
            ))}
          </dl>
          <p className="mt-3 text-xs text-gray-500">
            Counted from {formatTimestamp(tenant.usage.period_start)} (UTC). Storage is not measured yet, so it is not shown.
          </p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Feature flags for this workspace</CardTitle>
        </CardHeader>
        <CardContent>
          {Object.keys(tenant.flags).length === 0 ? (
            <p className="text-sm text-gray-600">No feature flags are defined.</p>
          ) : (
            <ul className="space-y-1 text-sm">
              {Object.entries(tenant.flags).map(([key, enabled]) => (
                <li key={key} className="flex justify-between border-b border-gray-100 py-1">
                  <span className="font-mono">{key}</span>
                  <span>{enabled ? 'On' : 'Off'}</span>
                </li>
              ))}
            </ul>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
