'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import Link from 'next/link'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, formatTimestamp, TenantSummary } from '@/lib/admin'

const PAGE_SIZE = 25
const MIN_REASON_LENGTH = 3

export default function TenantsPage() {
  const [queryText, setQueryText] = useState('')
  const [search, setSearch] = useState('')
  const [statusFilter, setStatusFilter] = useState<'' | 'active' | 'suspended'>('')
  const [offset, setOffset] = useState(0)
  const [items, setItems] = useState<TenantSummary[]>([])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')
  const [notice, setNotice] = useState('')
  const [suspendingId, setSuspendingId] = useState<string | null>(null)
  const [reason, setReason] = useState('')
  const [busy, setBusy] = useState(false)

  const load = useCallback(async () => {
    setError('')
    try {
      const page = await adminApi.listTenants({
        q: search,
        status: statusFilter || undefined,
        limit: PAGE_SIZE,
        offset,
      })
      setItems(page.items)
      setTotal(page.total)
    } catch (err) {
      setError(errorDetail(err, 'The tenants could not be loaded.'))
    }
  }, [search, statusFilter, offset])

  useEffect(() => {
    load()
  }, [load])

  const applySearch = (event: FormEvent) => {
    event.preventDefault()
    setOffset(0)
    setSearch(queryText.trim())
  }

  const beginSuspend = (tenant: TenantSummary) => {
    setNotice('')
    setSuspendingId(tenant.id)
    setReason('')
  }

  const confirmSuspend = async (tenant: TenantSummary) => {
    setBusy(true)
    setError('')
    try {
      await adminApi.suspendTenant(tenant.id, reason.trim())
      setNotice(`${tenant.name} is suspended. Its users are signed out and cannot sign in until it is reactivated.`)
      setSuspendingId(null)
      setReason('')
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The tenant could not be suspended.'))
    } finally {
      setBusy(false)
    }
  }

  const reactivate = async (tenant: TenantSummary) => {
    setBusy(true)
    setError('')
    setNotice('')
    try {
      await adminApi.reactivateTenant(tenant.id)
      setNotice(`${tenant.name} is active again.`)
      await load()
    } catch (err) {
      setError(errorDetail(err, 'The tenant could not be reactivated.'))
    } finally {
      setBusy(false)
    }
  }

  const hasPrevious = offset > 0
  const hasNext = offset + PAGE_SIZE < total

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Tenants</h1>
        <p className="text-sm text-gray-600">Find a workspace, suspend it, or bring it back.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Search</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={applySearch} className="flex flex-wrap items-end gap-3" role="search">
            <div className="flex-1 min-w-[220px]">
              <Label htmlFor="tenant-search">Name, slug or email</Label>
              <Input
                id="tenant-search"
                value={queryText}
                onChange={e => setQueryText(e.target.value)}
                placeholder="acme"
              />
            </div>
            <div>
              <Label htmlFor="tenant-status">Status</Label>
              <select
                id="tenant-status"
                className="block h-10 rounded-md border border-gray-300 px-3 text-sm"
                value={statusFilter}
                onChange={e => {
                  setOffset(0)
                  setStatusFilter(e.target.value as '' | 'active' | 'suspended')
                }}
              >
                <option value="">All</option>
                <option value="active">Active</option>
                <option value="suspended">Suspended</option>
              </select>
            </div>
            <Button type="submit">Search</Button>
          </form>
        </CardContent>
      </Card>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
      {notice && <p role="status" className="text-sm text-green-700">{notice}</p>}

      <Card>
        <CardContent className="p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-3 font-medium">Tenant</th>
                <th className="px-4 py-3 font-medium">Email</th>
                <th className="px-4 py-3 font-medium">Plan</th>
                <th className="px-4 py-3 font-medium">Status</th>
                <th className="px-4 py-3 font-medium">Created</th>
                <th className="px-4 py-3 font-medium">Actions</th>
              </tr>
            </thead>
            <tbody>
              {items.length === 0 && (
                <tr>
                  <td colSpan={6} className="px-4 py-6 text-center text-gray-500">No tenants match.</td>
                </tr>
              )}
              {items.map(tenant => (
                <tr key={tenant.id} className="border-t border-gray-100 align-top">
                  <td className="px-4 py-3">
                    <div className="font-medium text-gray-900">{tenant.name}</div>
                    <div className="text-xs text-gray-500">{tenant.slug}</div>
                  </td>
                  <td className="px-4 py-3 text-gray-700">{tenant.email}</td>
                  <td className="px-4 py-3 text-gray-700">{tenant.plan}</td>
                  <td className="px-4 py-3">
                    {tenant.is_active ? (
                      <span className="rounded-full bg-green-100 px-2 py-0.5 text-xs text-green-800">Active</span>
                    ) : (
                      <span className="rounded-full bg-red-100 px-2 py-0.5 text-xs text-red-800">Suspended</span>
                    )}
                    {!tenant.is_active && tenant.suspension_reason && (
                      <div className="mt-1 text-xs text-gray-600">{tenant.suspension_reason}</div>
                    )}
                  </td>
                  <td className="px-4 py-3 text-gray-700">{formatTimestamp(tenant.created_at)}</td>
                  <td className="px-4 py-3">
                    <div className="flex flex-col gap-2">
                      <Link href={`/admin/tenants/${tenant.id}`} className="text-blue-700 underline">
                        View
                      </Link>
                      {tenant.is_active && suspendingId !== tenant.id && (
                        <button
                          type="button"
                          className="text-left text-red-700 underline disabled:opacity-50"
                          onClick={() => beginSuspend(tenant)}
                          disabled={busy}
                        >
                          Suspend
                        </button>
                      )}
                      {tenant.is_active && suspendingId === tenant.id && (
                        <form
                          className="space-y-2"
                          onSubmit={e => {
                            e.preventDefault()
                            confirmSuspend(tenant)
                          }}
                        >
                          <Label htmlFor={`reason-${tenant.id}`}>Reason (shown in the audit trail)</Label>
                          <Input
                            id={`reason-${tenant.id}`}
                            value={reason}
                            onChange={e => setReason(e.target.value)}
                            maxLength={500}
                          />
                          <div className="flex gap-2">
                            <Button
                              type="submit"
                              className="bg-red-600 text-white hover:bg-red-700"
                              disabled={busy || reason.trim().length < MIN_REASON_LENGTH}
                            >
                              Confirm suspension
                            </Button>
                            <Button type="button" variant="outline" onClick={() => setSuspendingId(null)}>
                              Cancel
                            </Button>
                          </div>
                        </form>
                      )}
                      {!tenant.is_active && (
                        <button
                          type="button"
                          className="text-left text-green-700 underline disabled:opacity-50"
                          onClick={() => reactivate(tenant)}
                          disabled={busy}
                        >
                          Reactivate
                        </button>
                      )}
                    </div>
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <div className="flex items-center justify-between text-sm text-gray-600">
        <span>
          {total === 0 ? '0 tenants' : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} of ${total}`}
        </span>
        <div className="flex gap-2">
          <Button variant="outline" disabled={!hasPrevious} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>
            Previous
          </Button>
          <Button variant="outline" disabled={!hasNext} onClick={() => setOffset(offset + PAGE_SIZE)}>
            Next
          </Button>
        </div>
      </div>
    </div>
  )
}
