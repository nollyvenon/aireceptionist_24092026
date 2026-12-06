'use client'

import { useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'

type WorkspaceProfile = { name: string; email: string; phone: string | null; timezone: string }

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
              {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
              {message && <p role="status" className="text-sm text-green-700">{message}</p>}
              <Button
                onClick={handleSave}
                disabled={!loaded || saving}
                className="bg-blue-600 hover:bg-blue-700"
              >
                {saving ? 'Saving...' : 'Save Changes'}
              </Button>
            </CardContent>
          </Card>

          <Card className="bg-white">
            <CardHeader>
              <CardTitle>Phone Numbers</CardTitle>
            </CardHeader>
            <CardContent>
              <p className="text-gray-500 mb-4">Manage your phone numbers connected to VoiceDesk</p>
              {!showPhoneForm ? (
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
              )}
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
                  <p className="font-semibold text-gray-900">Starter</p>
                </div>
                <Button variant="outline" className="w-full">
                  Upgrade Plan
                </Button>
                <Button variant="outline" className="w-full">
                  View Invoices
                </Button>
              </div>
            </CardContent>
          </Card>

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
