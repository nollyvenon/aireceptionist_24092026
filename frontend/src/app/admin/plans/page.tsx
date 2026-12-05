'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, formatPrice, Plan, PlanInput } from '@/lib/admin'

/** Form state. Numbers stay as text until they are sent; a blank price means the plan is priced by contract. */
type PlanDraft = {
  code: string
  name: string
  price: string
  currency: string
  calls: string
  sms: string
  seats: string
  sortOrder: string
}

const EMPTY_DRAFT: PlanDraft = {
  code: '',
  name: '',
  price: '',
  currency: 'USD',
  calls: '',
  sms: '',
  seats: '',
  sortOrder: '0',
}

function draftFromPlan(plan: Plan): PlanDraft {
  return {
    code: plan.code,
    name: plan.name,
    price: plan.monthly_price_cents === null ? '' : String(plan.monthly_price_cents / 100),
    currency: plan.currency,
    calls: String(plan.calls_per_month),
    sms: String(plan.sms_per_month),
    seats: String(plan.max_seats),
    sortOrder: String(plan.sort_order),
  }
}

/** Converts a draft to the API shape. Returns null when a number is missing or not a whole number. */
function toInput(draft: PlanDraft): PlanInput | null {
  const calls = Number(draft.calls)
  const sms = Number(draft.sms)
  const seats = Number(draft.seats)
  const sortOrder = Number(draft.sortOrder || '0')
  const price = draft.price.trim() === '' ? null : Math.round(Number(draft.price) * 100)
  const values = [calls, sms, seats, sortOrder]
  if (values.some(value => !Number.isInteger(value))) return null
  if (price !== null && !Number.isInteger(price)) return null
  return {
    code: draft.code.trim(),
    name: draft.name.trim(),
    monthly_price_cents: price,
    currency: draft.currency.trim().toUpperCase(),
    calls_per_month: calls,
    sms_per_month: sms,
    max_seats: seats,
    sort_order: sortOrder,
  }
}

function PlanFields({
  idPrefix,
  draft,
  onChange,
  lockCode,
}: {
  idPrefix: string
  draft: PlanDraft
  onChange: (next: PlanDraft) => void
  lockCode: boolean
}) {
  const set = (key: keyof PlanDraft) => (event: React.ChangeEvent<HTMLInputElement>) =>
    onChange({ ...draft, [key]: event.target.value })

  return (
    <div className="grid gap-3 sm:grid-cols-4">
      <div>
        <Label htmlFor={`${idPrefix}-code`}>Code</Label>
        <Input id={`${idPrefix}-code`} value={draft.code} onChange={set('code')} disabled={lockCode} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-name`}>Name</Label>
        <Input id={`${idPrefix}-name`} value={draft.name} onChange={set('name')} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-price`}>Monthly price (blank for contract)</Label>
        <Input id={`${idPrefix}-price`} inputMode="decimal" value={draft.price} onChange={set('price')} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-currency`}>Currency</Label>
        <Input id={`${idPrefix}-currency`} value={draft.currency} onChange={set('currency')} maxLength={3} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-calls`}>Calls per month</Label>
        <Input id={`${idPrefix}-calls`} inputMode="numeric" value={draft.calls} onChange={set('calls')} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-sms`}>SMS per month</Label>
        <Input id={`${idPrefix}-sms`} inputMode="numeric" value={draft.sms} onChange={set('sms')} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-seats`}>Maximum seats</Label>
        <Input id={`${idPrefix}-seats`} inputMode="numeric" value={draft.seats} onChange={set('seats')} />
      </div>
      <div>
        <Label htmlFor={`${idPrefix}-sort`}>Sort order</Label>
        <Input id={`${idPrefix}-sort`} inputMode="numeric" value={draft.sortOrder} onChange={set('sortOrder')} />
      </div>
    </div>
  )
}

export default function PlansPage() {
  const [plans, setPlans] = useState<Plan[]>([])
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [createDraft, setCreateDraft] = useState<PlanDraft>(EMPTY_DRAFT)
  const [editingCode, setEditingCode] = useState<string | null>(null)
  const [editDraft, setEditDraft] = useState<PlanDraft>(EMPTY_DRAFT)
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    try {
      setPlans(await adminApi.listPlans(true))
    } catch (err) {
      setError(errorDetail(err, 'The plans could not be loaded.'))
    }
  }, [])

  useEffect(() => {
    load()
  }, [load])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    const input = toInput(createDraft)
    if (!input) {
      setError('Calls, SMS, seats and sort order must be whole numbers, and the price must be a number.')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      const created = await adminApi.createPlan(input)
      setNotice(`Plan ${created.code} created.`)
      setCreateDraft(EMPTY_DRAFT)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The plan could not be created.'))
    } finally {
      setBusy(false)
    }
  }

  const saveEdit = async (code: string) => {
    const input = toInput({ ...editDraft, code })
    if (!input) {
      setError('Calls, SMS, seats and sort order must be whole numbers, and the price must be a number.')
      return
    }
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await adminApi.updatePlan(code, {
        name: input.name,
        monthly_price_cents: input.monthly_price_cents,
        currency: input.currency,
        calls_per_month: input.calls_per_month,
        sms_per_month: input.sms_per_month,
        max_seats: input.max_seats,
        sort_order: input.sort_order,
      })
      setNotice(`Plan ${code} saved.`)
      setEditingCode(null)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The plan could not be saved.'))
    } finally {
      setBusy(false)
    }
  }

  const toggleAvailability = async (plan: Plan) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await adminApi.updatePlan(plan.code, { is_active: !plan.is_active })
      setNotice(plan.is_active ? `Plan ${plan.code} is no longer offered.` : `Plan ${plan.code} is offered again.`)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The plan could not be updated.'))
    } finally {
      setBusy(false)
    }
  }

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Plans</h1>
        <p className="text-sm text-gray-600">
          Plans set the limits a workspace is measured against. A plan is stopped, not deleted, so existing workspaces keep their limits.
        </p>
      </div>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}

      <Card>
        <CardHeader>
          <CardTitle>Plan catalogue</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-3 font-medium">Plan</th>
                <th className="px-4 py-3 font-medium">Price</th>
                <th className="px-4 py-3 font-medium">Calls</th>
                <th className="px-4 py-3 font-medium">SMS</th>
                <th className="px-4 py-3 font-medium">Seats</th>
                <th className="px-4 py-3 font-medium">Offered</th>
                <th className="px-4 py-3 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {plans.map(plan => (
                <tr key={plan.code} className="border-t border-gray-100 align-top">
                  <td className="px-4 py-3">
                    <div className="font-medium text-gray-900">{plan.name}</div>
                    <div className="font-mono text-xs text-gray-500">{plan.code}</div>
                  </td>
                  <td className="px-4 py-3">{formatPrice(plan.monthly_price_cents, plan.currency)}</td>
                  <td className="px-4 py-3">{plan.calls_per_month.toLocaleString()}</td>
                  <td className="px-4 py-3">{plan.sms_per_month.toLocaleString()}</td>
                  <td className="px-4 py-3">{plan.max_seats.toLocaleString()}</td>
                  <td className="px-4 py-3">{plan.is_active ? 'Yes' : 'No'}</td>
                  <td className="px-4 py-3">
                    {editingCode === plan.code ? (
                      <div className="space-y-3 min-w-[480px]">
                        <PlanFields
                          idPrefix={`edit-${plan.code}`}
                          draft={editDraft}
                          onChange={setEditDraft}
                          lockCode
                        />
                        <div className="flex gap-2">
                          <Button onClick={() => saveEdit(plan.code)} disabled={busy}>Save</Button>
                          <Button variant="outline" onClick={() => setEditingCode(null)}>Cancel</Button>
                        </div>
                      </div>
                    ) : (
                      <div className="flex flex-col items-start gap-2">
                        <button
                          type="button"
                          className="text-blue-700 underline"
                          onClick={() => {
                            setEditingCode(plan.code)
                            setEditDraft(draftFromPlan(plan))
                          }}
                        >
                          Edit
                        </button>
                        <button
                          type="button"
                          className="text-red-700 underline disabled:opacity-50"
                          onClick={() => toggleAvailability(plan)}
                          disabled={busy}
                        >
                          {plan.is_active ? 'Stop offering' : 'Offer again'}
                        </button>
                      </div>
                    )}
                  </td>
                </tr>
              ))}
              {plans.length === 0 && (
                <tr>
                  <td colSpan={7} className="px-4 py-6 text-center text-gray-500">No plans yet.</td>
                </tr>
              )}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Add a plan</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={create} className="space-y-4">
            <PlanFields idPrefix="create" draft={createDraft} onChange={setCreateDraft} lockCode={false} />
            <Button type="submit" disabled={busy}>Create plan</Button>
          </form>
        </CardContent>
      </Card>
    </div>
  )
}
