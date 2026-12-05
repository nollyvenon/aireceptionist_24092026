'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, formatTimestamp, LogLevel, LogQuery, SystemLogEntry, toIsoOrUndefined } from '@/lib/admin'

const PAGE_SIZE = 50
const UUID_PATTERN = /^[0-9a-f]{8}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{4}-[0-9a-f]{12}$/i

type Filters = {
  level: '' | LogLevel
  component: string
  tenantId: string
  text: string
  since: string
  until: string
}

const EMPTY_FILTERS: Filters = { level: '', component: '', tenantId: '', text: '', since: '', until: '' }

export default function SystemLogsPage() {
  const [filters, setFilters] = useState<Filters>(EMPTY_FILTERS)
  const [applied, setApplied] = useState<Filters>(EMPTY_FILTERS)
  const [offset, setOffset] = useState(0)
  const [entries, setEntries] = useState<SystemLogEntry[]>([])
  const [total, setTotal] = useState(0)
  const [error, setError] = useState('')

  const load = useCallback(async () => {
    setError('')
    const query: LogQuery = {
      level: applied.level || undefined,
      component: applied.component.trim() || undefined,
      tenant_id: applied.tenantId.trim() || undefined,
      q: applied.text.trim() || undefined,
      since: toIsoOrUndefined(applied.since),
      until: toIsoOrUndefined(applied.until),
      limit: PAGE_SIZE,
      offset,
    }
    try {
      const page = await adminApi.listSystemLogs(query)
      setEntries(page.items)
      setTotal(page.total)
    } catch (err) {
      setError(errorDetail(err, 'The system log could not be loaded.'))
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
        <h1 className="text-2xl font-bold text-gray-900">System log</h1>
        <p className="text-sm text-gray-600">Operational events, newest first. Filters combine.</p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Filters</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={apply} className="grid gap-3 md:grid-cols-4" role="search">
            <div>
              <Label htmlFor="log-level">Level</Label>
              <select
                id="log-level"
                className="block h-10 w-full rounded-md border border-gray-300 px-3 text-sm"
                value={filters.level}
                onChange={e => setFilters({ ...filters, level: e.target.value as '' | LogLevel })}
              >
                <option value="">All levels</option>
                <option value="info">Info</option>
                <option value="warning">Warning</option>
                <option value="error">Error</option>
              </select>
            </div>
            <div>
              <Label htmlFor="log-component">Component</Label>
              <Input id="log-component" value={filters.component} onChange={e => setFilters({ ...filters, component: e.target.value })} placeholder="backup" />
            </div>
            <div>
              <Label htmlFor="log-tenant">Tenant id</Label>
              <Input id="log-tenant" value={filters.tenantId} onChange={e => setFilters({ ...filters, tenantId: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="log-text">Message contains</Label>
              <Input id="log-text" value={filters.text} onChange={e => setFilters({ ...filters, text: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="log-since">From</Label>
              <Input id="log-since" type="datetime-local" value={filters.since} onChange={e => setFilters({ ...filters, since: e.target.value })} />
            </div>
            <div>
              <Label htmlFor="log-until">To</Label>
              <Input id="log-until" type="datetime-local" value={filters.until} onChange={e => setFilters({ ...filters, until: e.target.value })} />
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
                <th className="px-4 py-3 font-medium">Level</th>
                <th className="px-4 py-3 font-medium">Component</th>
                <th className="px-4 py-3 font-medium">Message</th>
                <th className="px-4 py-3 font-medium">Tenant</th>
              </tr>
            </thead>
            <tbody>
              {entries.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-gray-500">No entries match.</td>
                </tr>
              )}
              {entries.map(entry => (
                <tr key={entry.id} className="border-t border-gray-100 align-top">
                  <td className="px-4 py-3 whitespace-nowrap">{formatTimestamp(entry.created_at)}</td>
                  <td className="px-4 py-3">
                    <span className={entry.level === 'error' ? 'text-red-700' : entry.level === 'warning' ? 'text-amber-700' : 'text-gray-700'}>
                      {entry.level}
                    </span>
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{entry.component}</td>
                  <td className="px-4 py-3">
                    <div>{entry.message}</div>
                    {Object.keys(entry.details).length > 0 && (
                      <pre className="mt-1 whitespace-pre-wrap text-xs text-gray-500">{JSON.stringify(entry.details)}</pre>
                    )}
                  </td>
                  <td className="px-4 py-3 font-mono text-xs">{entry.tenant_id ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <div className="flex items-center justify-between text-sm text-gray-600">
        <span>{total === 0 ? '0 entries' : `${offset + 1}–${Math.min(offset + PAGE_SIZE, total)} of ${total}`}</span>
        <div className="flex gap-2">
          <Button variant="outline" disabled={!hasPrevious} onClick={() => setOffset(Math.max(0, offset - PAGE_SIZE))}>Previous</Button>
          <Button variant="outline" disabled={!hasNext} onClick={() => setOffset(offset + PAGE_SIZE)}>Next</Button>
        </div>
      </div>
    </div>
  )
}
