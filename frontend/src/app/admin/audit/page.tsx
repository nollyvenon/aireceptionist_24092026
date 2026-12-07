'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, AuditEntry, AuditQuery, formatTimestamp, toIsoOrUndefined } from '@/lib/admin'

const PAGE_SIZE = 50
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

type Filters = { action: string; tenantId: string; since: string; until: string }

const EMPTY_FILTERS: Filters = { action: '', tenantId: '', since: '', until: '' }

export default function AuditPage() {
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS)
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS)
  const [offset, setOffset] = useState(0)
  const [entries, setEntries] = useState<AuditEntry[]>([])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    const query: AuditQuery = {
      action: applied.action.trim() || undefined,
      tenant_id: applied.tenantId.trim() || undefined,
      since: toIsoOrUndefined(applied.since),
      until: toIsoOrUndefined(applied.until),
      limit: PAGE_SIZE,
      offset,
    }
    try {
      const page = await adminApi.listAuditLogs(query)
      setEntries(page.items)
      setTotal(page.total)
    } catch (err) {
      setError(errorDetail(err, 'The audit trail could not be loaded.'))
    }
  }, [applied, offset])

  useEffect(() => {
    load()
  }, [load])

  const apply = (event: FormEvent) => {
    event.preventDefault()
    if (filters.tenantId.trim() && !UUID_PATTERN.test(filters.tenantId.trim())) {
      setError('Enter the tenant id as a UUID.')
      return
    }
    setOffset(0)
    setApplied(filters)
  }

  const hasPrevious = offset > 0
  const hasNext = offset + PAGE_SIZE < total

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Audit trail</h1>
        <p className="text-sm text-gray-600">Every change a platform administrator or the operator CLI made, newest first.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={apply} className="grid gap-3 md:grid-cols-4" role="search">
            <div>
              <Label htmlFor="audit-action">Action</Label>
              <Input id="audit-action" value={filters.action} onChange={e => setFilters({ ...filters, action: e.target.value })} placeholder="tenant.suspended" />
            </div>
            <div>
              <Label htmlFor="audit-tenant">Tenant id</Label>
              <Input id="audit-tenant" value={filters.tenantId} onChange={e => setFilters({ ...filters, tenantId: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="audit-since">From</Label>
              <Input id="audit-since" type="datetime-local" value={filters.since} onChange={e => setFilters({ ...filters, since: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="audit-until">To</Label>
              <Input id="audit-until" type="datetime-local" value={filters.until} onChange={e => setFilters({ ...filters, until: e.target.value })} />
            </div>
            <div className="flex items-end gap-2">
              <Button type="submit">Apply</Button>
              <Button type="button" variant="outline" onClick={() => { setFilters(EMPTY_FILTERS); setApplied(EMPTY_FILTERS); setOffset(0) }}>
                Clear
              </Button>
            </div>
          </form>
        </CardContent>
      </Card>

      {error && <p role="alert" className="text-sm text-red-600">{error}</p>}

      <Card>
        <CardContent className="p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-3 font-medium">Time</th>
                <th className="px-4 py-3 font-medium">Actor</th>
                <th className="px-4 py-3 font-medium">Action</th>
                <th className="px-4 py-3 font-medium">Target</th>
                <th className="px-4 py-3 font-medium">Changes</th>
              </tr>
            </thead>
            <tbody>
              {entries.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-gray-500">No actions match.</td>
                </tr>
              )}
              {entries.map(entry => (
                <tr key={entry.id} className="border-t border-gray-100 align-top">
                  <td className="px-4 py-3 whitespace-nowrap">{formatTimestamp(entry.created_at)}</td>
                  <td className="px-4 py-3">{entry.actor_email ?? 'Operator CLI'}</td>
                  <td className="px-4 py-3 font-mono text-xs">{entry.action}</td>
                  <td className="px-4 py-3">
                    <div className="text-xs">{entry.target_type}</div>
                    <div className="font-mono text-xs text-gray-500">{entry.target_id}</div>
                    {entry.tenant_id && <div className="font-mono text-xs text-gray-500">tenant {entry.tenant_id}</div>}
                  </td>
                  <td className="px-4 py-3">
                    <pre className="whitespace-pre-wrap text-xs text-gray-700">{JSON.stringify(entry.changes)}</pre>
                    {entry.ip_address && <div className="mt-1 text-xs text-gray-500">from {entry.ip_address}</div>}
                  </td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <div className="flex items-center justify-between text-sm text-gray-600">
        <span>{total === 0 ? '0 actions' : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} of ${total}`}</span>
        <div className="flex gap-2">
          <Button variant="outline" disabled={!hasPrevious} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</Button>
          <Button variant="outline" disabled={!hasNext} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</Button>
        </div>
      </div>
    </div>
  )
}
