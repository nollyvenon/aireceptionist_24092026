'use client'

import { useCallback, useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'
import { useCurrentUser } from '@/hooks/useCurrentUser'
import { canAdministerBilling, canConfigure } from '@/lib/roles'
import GoogleSignInSetup from './google-sign-in-setup'
import AIDraftsSetup from './ai-drafts-setup'

type WorkspaceProfile = { name: string; email: string; phone: string | null; timezone: string }
type PlanPrice = { plan: string; amount_cents: number; currency: string }

const TIMEZONES: { value: string; label: string }[] = [
  { value: 'UTC', label: 'UTC' },
  { value: 'America/New_York', label: 'Eastern (America/New_York)' },
  { value: 'America/Chicago', label: 'Central (America/Chicago)' },
  { value: 'America/Denver', label: 'Mountain (America/Denver)' },
  { value: 'America/Los_Angeles', label: 'Pacific (America/Los_Angeles)' },
  { value: 'Europe/London', label: 'London (Europe/London)' },
  { value: 'Africa/Lagos', label: 'Lagos (Africa/Lagos)' },
]

export default function SettingsPage() {
  const { role } = useCurrentUser()
  const [formData, setFormData] = useState({
    companyName: '',
    email: '',
    phone: '',
    timezone: 'UTC',
  })
  const [loaded, setLoaded] = useState(false)
  const [saving, setSaving] = useState(false)
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  useEffect(() => {
    api
      .get<WorkspaceProfile>('/v1/workspace')
      .then(({ data }) => {
        setFormData({
          companyName: data.name,
          email: data.email,
          phone: data.phone ?? '',
          timezone: data.timezone,
        })
        setLoaded(true)
      })
      .catch((err) => setError(errorDetail(err, 'Could not load your company details.')))
  }, [])

  const handleChange = (e: React.ChangeEvent<HTMLInputElement | HTMLSelectElement>) => {
    const { name, value } = e.target
    setFormData(prev => ({ ...prev, [name]: value }))
  }

  const [plan, setPlan] = useState<string>('starter')
  const [prices, setPrices] = useState<PlanPrice[]>([])
  const isPlatformAdmin = role === 'super_admin'
  const [priceDrafts, setPriceDrafts] = useState<Record<string, string>>({})
  const [priceMessage, setPriceMessage] = useState('')
  const [priceError, setPriceError] = useState('')
  const [busyPlan, setBusyPlan] = useState<string | null>(null)
  const [billingMessage, setBillingMessage] = useState('')
  const [billingError, setBillingError] = useState('')

  const loadBilling = useCallback(async () => {
    const [subscription, plans] = await Promise.all([
      api.get<{ plan: string }>('/v1/billing/subscription').catch(() => null),
      api.get<PlanPrice[]>('/v1/billing/plans').catch(() => null),
    ])
    if (subscription) setPlan(subscription.data.plan)
    if (plans) setPrices(plans.data)
  }, [])

  useEffect(() => {
    const checkout = new URLSearchParams(window.location.search).get('checkout')
    if (checkout === 'success') {
      setBillingMessage('Payment received. Your plan updates once Stripe confirms it.')
    } else if (checkout === 'cancelled') {
      setBillingError('Checkout was cancelled. Your plan has not changed.')
    }
    loadBilling()
  }, [loadBilling])

  const choosePlan = async (target: string) => {
    setBusyPlan(target)
    setBillingMessage('')
    setBillingError('')
    try {
      const { data } = await api.post<{ url: string | null; changed: boolean; plan: string | null }>(
        '/v1/billing/checkout',
        { plan: target }
      )
      if (data.url) {
        window.location.href = data.url
        return
      }
      setPlan(target)
      setBillingMessage(`Your plan is now ${target}.`)
    } catch (err) {
      setBillingError(errorDetail(err, 'Could not change the plan. Try again.'))
    } finally {
      setBusyPlan(null)
    }
  }

  const openInvoices = async () => {
    setBusyPlan('portal')
    setBillingError('')
    try {
      const { data } = await api.post<{ url: string }>('/v1/billing/portal')
      window.location.href = data.url
    } catch (err) {
      setBillingError(errorDetail(err, 'Could not open billing. Try again.'))
      setBusyPlan(null)
    }
  }

  const cancelSubscription = async () => {
    if (!window.confirm('Cancel your subscription? Paid features stay on until the end of the billing period.')) return
    setBusyPlan('cancel')
    setBillingMessage('')
    setBillingError('')
    try {
      const { data } = await api.post<{ status: string }>('/v1/billing/cancel')
      setBillingMessage(
        data.status === 'cancellation_scheduled'
          ? 'Your subscription will end at the close of the billing period.'
          : 'Your subscription is cancelled.'
      )
      await loadBilling()
    } catch (err) {
      setBillingError(errorDetail(err, 'Could not cancel the subscription. Try again.'))
    } finally {
      setBusyPlan(null)
    }
  }

  const savePrice = async (target: string) => {
    const draft = priceDrafts[target] ?? ''
    const cents = Math.round(Number(draft) * 100)
    setPriceMessage('')
    setPriceError('')
    if (!Number.isFinite(cents) || cents <= 0) {
      setPriceError('Enter a price greater than zero.')
      return
    }
    try {
      await api.put(`/v1/billing/admin/plan-prices/${target}`, { amount_cents: cents, currency: 'USD' })
      setPriceMessage(`Saved the ${target} price.`)
      setPriceDrafts(prev => ({ ...prev, [target]: '' }))
      await loadBilling()
    } catch (err) {
      setPriceError(errorDetail(err, 'Could not save the price. Try again.'))
    }
  }

  const paidPlans = prices.filter(p => p.plan !== plan)
  const formatPrice = (p: PlanPrice) =>
    new Intl.NumberFormat('en-US', { style: 'currency', currency: p.currency }).format(p.amount_cents / 100)

  const [showPhoneForm, setShowPhoneForm] = useState(false)
  const [phoneNumber, setPhoneNumber] = useState('')
  const [phoneCountry, setPhoneCountry] = useState('')
  const [phoneSaving, setPhoneSaving] = useState(false)
  const [phoneMessage, setPhoneMessage] = useState('')
  const [phoneError, setPhoneError] = useState('')

  const addPhoneNumber = async (e: React.FormEvent) => {
    e.preventDefault()
    setPhoneSaving(true)
    setPhoneMessage('')
    setPhoneError('')
    try {
      await api.post('/v1/phone-numbers', {
        number: phoneNumber.trim(),
        country: phoneCountry.trim() || null,
      })
      setPhoneMessage(`Added ${phoneNumber.trim()}.`)
      setPhoneNumber('')
      setPhoneCountry('')
      setShowPhoneForm(false)
    } catch (err) {
      setPhoneError(errorDetail(err, 'Could not add the phone number. Try again.'))
    } finally {
      setPhoneSaving(false)
    }
  }

  const handleSave = async () => {
    setSaving(true)
    setMessage('')
    setError('')
    try {
      const { data } = await api.patch<WorkspaceProfile>('/v1/workspace', {
        name: formData.companyName,
        email: formData.email,
        phone: formData.phone,
        timezone: formData.timezone,
      })
      setFormData({
        companyName: data.name,
        email: data.email,
        phone: data.phone ?? '',
        timezone: data.timezone,
      })
      setMessage('Settings saved.')
    } catch (err) {
      setError(errorDetail(err, 'Could not save your settings. Try again.'))
    } finally {
      setSaving(false)
    }
  }

  return (
    <div>
      <h1 className="text-3xl font-bold text-gray-900 mb-8">Settings</h1>

      <div className="grid grid-cols-1 lg:grid-cols-3 gap-8">
        {/* Main Settings */}
        <div className="lg:col-span-2 space-y-6">
          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Company Information</CardTitle>
            </CardHeader>
            <CardContent className="space-y-4">
              {/* Disabling the fieldset makes every field read-only for roles that cannot configure the workspace. */}
              <fieldset disabled={!canConfigure(role)} className="space-y-4 min-w-0">
              <div className="space-y-2">
                <Label htmlFor="companyName">Company Name</Label>
                <Input
                  id="companyName"
                  name="companyName"
                  value={formData.companyName}
                  onChange={handleChange}
                  className="w-full"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="email">Email</Label>
                <Input
                  id="email"
                  name="email"
                  type="email"
                  value={formData.email}
                  onChange={handleChange}
                  className="w-full"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="phone">Phone</Label>
                <Input
                  id="phone"
                  name="phone"
                  value={formData.phone}
                  onChange={handleChange}
                  className="w-full"
                />
              </div>
              <div className="space-y-2">
                <Label htmlFor="timezone">Timezone</Label>
                <select
                  id="timezone"
                  name="timezone"
                  value={formData.timezone}
                  onChange={handleChange}
                  className="w-full px-4 py-2 border border-gray-300 rounded-lg focus:outline-none focus:ring-2 focus:ring-blue-500"
                >
                  {TIMEZONES.map(tz => (
                    <option key={tz.value} value={tz.value}>
                      {tz.label}
                    </option>
                  ))}
                </select>
              </div>
              </fieldset>
              {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
              {message && <p role="status" className="text-sm text-green-700">{message}</p>}
              {canConfigure(role) && (
                <Button
                  onClick={handleSave}
                  disabled={!loaded || saving}
                  className="bg-blue-600 hover:bg-blue-700"
                >
                  {saving ? 'Saving...' : 'Save Changes'}
                </Button>
              )}
            </CardContent>
          </Card>

          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Phone Numbers</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-gray-500 mb-4">Manage your phone numbers connected to VoiceDesk</p>
              {canConfigure(role) && (!showPhoneForm ? (
                <Button onClick={() => setShowPhoneForm(true)} className="bg-blue-600 hover:bg-blue-700">
                  + Add Phone Number
                </Button>
              ) : (
                <form onSubmit={addPhoneNumber} className="space-y-3">
                  <div className="space-y-2">
                    <Label htmlFor="phoneNumber">Phone Number</Label>
                    <Input
                      id="phoneNumber"
                      value={phoneNumber}
                      onChange={e => setPhoneNumber(e.target.value)}
                      placeholder="+15551234567"
                      required
                    />
                  </div>
                  <div className="space-y-2">
                    <Label htmlFor="phoneCountry">Country (optional)</Label>
                    <Input
                      id="phoneCountry"
                      value={phoneCountry}
                      onChange={e => setPhoneCountry(e.target.value)}
                      placeholder="US"
                      maxLength={100}
                    />
                  </div>
                  <div className="flex gap-2">
                    <Button type="submit" disabled={phoneSaving} className="bg-blue-600 hover:bg-blue-700">
                      {phoneSaving ? 'Adding...' : 'Add Number'}
                    </Button>
                    <Button type="button" variant="outline" onClick={() => setShowPhoneForm(false)}>
                      Cancel
                    </Button>
                  </div>
                </form>
              ))}
              {phoneMessage && <p role="status" className="text-sm text-green-700 mt-3">{phoneMessage}</p>}
              {phoneError && <p role="alert" className="text-sm text-red-600 mt-3">{phoneError}</p>}
            </CardContent>
          </Card>
        </div>

        {/* Sidebar */}
        <div className="space-y-6">
          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Plan & Billing</CardTitle>
            </CardHeader>
            <CardContent>
              <div className="space-y-3">
                <div>
                  <p className="text-sm text-gray-600">Current Plan</p>
                  <p className="font-semibold text-gray-900 capitalize">{plan}</p>
                </div>
                {paidPlans.length === 0 && (
                  <p className="text-sm text-gray-500">Paid plans are not available yet.</p>
                )}
                {canAdministerBilling(role) && paidPlans.map(p => (
                  <Button
                    key={p.plan}
                    variant="outline"
                    className="w-full"
                    disabled={busyPlan !== null}
                    onClick={() => choosePlan(p.plan)}
                  >
                    {busyPlan === p.plan
                      ? 'Working...'
                      : `Choose ${p.plan.charAt(0).toUpperCase()}${p.plan.slice(1)} · ${formatPrice(p)}/mo`}
                  </Button>
                ))}
                {billingMessage && <p role="status" className="text-sm text-green-700">{billingMessage}</p>}
                {billingError && <p role="alert" className="text-sm text-red-600">{billingError}</p>}
                <Button variant="outline" className="w-full" disabled={busyPlan !== null} onClick={openInvoices}>
                  {busyPlan === 'portal' ? 'Opening billing...' : 'View Invoices'}
                </Button>
                {canAdministerBilling(role) && (plan === 'professional' || plan === 'business') && (
                  <Button
                    variant="outline"
                    className="w-full text-red-700"
                    disabled={busyPlan !== null}
                    onClick={cancelSubscription}
                  >
                    {busyPlan === 'cancel' ? 'Cancelling...' : 'Cancel Subscription'}
                  </Button>
                )}
              </div>
            </CardContent>
          </Card>

          {isPlatformAdmin && <GoogleSignInSetup />}

          {isPlatformAdmin && <AIDraftsSetup />}

          {isPlatformAdmin && (
            <Card className="bg-white">
              <CardHeader>
                <CardTitle>Plan Prices (platform administrator)</CardTitle>
              </CardHeader>
              <CardContent className="space-y-4">
                <p className="text-sm text-gray-500">
                  New checkouts use the price you save. Existing subscriptions keep the price they started with.
                </p>
                {['professional', 'business'].map(target => {
                  const current = prices.find(p => p.plan === target)
                  return (
                    <div key={target} className="space-y-2">
                      <Label htmlFor={`price-${target}`} className="capitalize">
                        {target} ({current ? formatPrice(current) + '/mo' : 'not set'})
                      </Label>
                      <div className="flex gap-2">
                        <Input
                          id={`price-${target}`}
                          inputMode="decimal"
                          placeholder="Monthly price in USD"
                          value={priceDrafts[target] ?? ''}
                          onChange={e => setPriceDrafts(prev => ({ ...prev, [target]: e.target.value }))}
                        />
                        <Button type="button" onClick={() => savePrice(target)}>
                          Save
                        </Button>
                      </div>
                    </div>
                  )
                })}
                {priceMessage && <p role="status" className="text-sm text-green-700">{priceMessage}</p>}
                {priceError && <p role="alert" className="text-sm text-red-600">{priceError}</p>}
              </CardContent>
            </Card>
          )}

          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Team</CardTitle>
            </CardHeader>
            <CardContent>
              <Button className="w-full bg-blue-600 hover:bg-blue-700">
                + Invite Team Member
              </Button>
            </CardContent>
          </Card>

          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Security</CardTitle>
            </CardHeader>
            <CardContent>
              <Button variant="outline" className="w-full">
                Change Password
              </Button>
            </CardContent>
          </Card>
        </div>
      </div>
    </div>
  )
}
