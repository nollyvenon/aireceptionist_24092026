'use client'

import { useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'
import { adminApi, BackupHealth, BackupRun, BackupStatus, formatTimestamp } from '@/lib/admin'

const HEALTH_COPY: Record<BackupHealth, { label: string; className: string; detail: string }> = {
  ok: {
    label: 'Healthy',
    className: 'bg-green-100 text-green-800',
    detail: 'Every required backup succeeded within the allowed age.',
  },
  stale: {
    label: 'Stale',
    className: 'bg-amber-100 text-amber-800',
    detail: 'A required backup has no successful run within the allowed age.',
  },
  failing: {
    label: 'Failing',
    className: 'bg-red-100 text-red-800',
    detail: 'The latest run of a backup failed. Check the system log for the error.',
  },
  unknown: {
    label: 'No runs reported',
    className: 'bg-gray-100 text-gray-800',
    detail: 'No backup job has reported a run yet.',
  },
}

function RunCell({ run }: { run: BackupRun | null }) {
  if (!run) return <span className="text-gray-500">None reported</span>
  return (
    <span className={run.status === 'failed' ? 'text-red-700' : 'text-green-700'}>
      {run.status} · {formatTimestamp(run.started_at)}
    </span>
  )
}

export default function BackupsPage() {
  const [status, setStatus] = useState<BackupStatus | null>(null)
  const [error, setError] = useState('')

  useEffect(() => {
    adminApi
      .backupStatus()
      .then(setStatus)
      .catch(err => setError(errorDetail(err, 'The backup status could not be loaded.')))
  }, [])

  if (error) {
    return <p role="alert" className="text-sm text-red-600">{error}</p>
  }
  if (!status) {
    return <p className="text-sm text-gray-600">Loading backup status…</p>
  }

  const health = HEALTH_COPY[status.health]

  return (
    <div className="space-y-6">
      <div>
        <h1 className="text-2xl font-bold text-gray-900">Backups</h1>
        <p className="text-sm text-gray-600">
          Backup jobs run outside the application and report each run to it. A successful backup must be newer than {status.max_age_hours} hours.
        </p>
      </div>

      <Card>
        <CardHeader>
          <CardTitle>Overall</CardTitle>
        </CardHeader>
        <CardContent className="space-y-2">
          <span className={`inline-block rounded-full px-3 py-1 text-sm font-medium ${health.className}`} data-testid="backup-health">
            {health.label}
          </span>
          <p className="text-sm text-gray-700">{health.detail}</p>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>By kind</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-3 font-medium">Kind</th>
                <th className="px-4 py-3 font-medium">Required</th>
                <th className="px-4 py-3 font-medium">Last success</th>
                <th className="px-4 py-3 font-medium">Latest run</th>
              </tr>
            </thead>
            <tbody>
              {status.kinds.map(kind => (
                <tr key={kind.kind} className="border-t border-gray-100">
                  <td className="px-4 py-3 font-medium">{kind.kind}</td>
                  <td className="px-4 py-3">{kind.required ? 'Yes' : 'Only once reported'}</td>
                  <td className="px-4 py-3">{kind.last_success_at ? formatTimestamp(kind.last_success_at) : 'Never'}</td>
                  <td className="px-4 py-3"><RunCell run={kind.latest_run} /></td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>Recent runs</CardTitle>
        </CardHeader>
        <CardContent className="p-0">
          <table className="w-full text-sm">
            <thead className="bg-gray-50 text-left text-gray-600">
              <tr>
                <th className="px-4 py-3 font-medium">Started</th>
                <th className="px-4 py-3 font-medium">Kind</th>
                <th className="px-4 py-3 font-medium">Result</th>
                <th className="px-4 py-3 font-medium">Size</th>
                <th className="px-4 py-3 font-medium">Location or error</th>
              </tr>
            </thead>
            <tbody>
              {status.recent_runs.length === 0 && (
                <tr>
                  <td colSpan={5} className="px-4 py-6 text-center text-gray-500">No runs reported yet.</td>
                </tr>
              )}
              {status.recent_runs.map(run => (
                <tr key={run.id} className="border-t border-gray-100 align-top">
                  <td className="px-4 py-3 whitespace-nowrap">{formatTimestamp(run.started_at)}</td>
                  <td className="px-4 py-3">{run.kind}</td>
                  <td className="px-4 py-3">{run.status}</td>
                  <td className="px-4 py-3">{run.size_bytes === null ? '—' : `${(run.size_bytes / 1024 / 1024).toFixed(1)} MB`}</td>
                  <td className="px-4 py-3 text-xs">{run.status === 'failed' ? run.error_message ?? 'No error text' : run.location ?? '—'}</td>
                </tr>
              ))}
            </tbody>
          </table>
        </CardContent>
      </Card>
    </div>
  )
}
