'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'
import { canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

type Company = { id: string; name: string; industry: string | null; website: string | null }

export default function CompaniesPage() {
  const { role } = useCurrentUser()
  const [companies, setCompanies] = useState<Company[]>([])
  const [search, setSearch] = useState('')
  const [name, setName] = useState('')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')

  const load = useCallback(async (term: string) => {
    const response = await api.get('/v1/companies', { params: { search: term || undefined, page_size: 100 } })
    setCompanies(response.data.items)
  }, [])

  useEffect(() => {
    load(search).catch((err) => setError(errorDetail(err, 'Companies could not be loaded.')))
  }, [load, search])

  const create = async (event: FormEvent) => {
    event.preventDefault()
    setError('')
    setMessage('')
    try {
      await api.post('/v1/companies', { name })
      setMessage(`Added ${name.trim()}.`)
      setName('')
      await load(search)
    } catch (err) {
      setError(errorDetail(err, 'The company could not be saved.'))
    }
  }

  return (
    <div className="space-y-6">
      <h1 className="text-3xl font-bold text-gray-900">Companies</h1>

      {canWrite(role) && (
        <Card className="bg-white">
          <CardHeader>
            <CardTitle>Add a company</CardTitle>
          </CardHeader>
          <CardContent>
            <form onSubmit={create} className="flex flex-wrap items-end gap-3">
              <div className="space-y-2">
                <Label htmlFor="company-name">Company name</Label>
                <Input id="company-name" value={name} onChange={(e) => setName(e.target.value)} required />
              </div>
              <Button type="submit">Save company</Button>
            </form>
            {message && <p role="status" className="mt-3 text-sm text-gray-700">{message}</p>}
            {error && <p role="alert" className="mt-3 text-sm text-red-600">{error}</p>}
          </CardContent>
        </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>All companies</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          <div className="space-y-2">
            <Label htmlFor="company-search">Search companies</Label>
            <Input id="company-search" value={search} onChange={(e) => setSearch(e.target.value)} />
          </div>
          {companies.length === 0 ? (
            <p className="py-8 text-center text-gray-500">No companies yet</p>
          ) : (
            <table className="w-full text-sm">
              <thead className="border-b">
                <tr className="text-left">
                  <th className="pb-3 font-semibold text-gray-700">Name</th>
                  <th className="pb-3 font-semibold text-gray-700">Industry</th>
                  <th className="pb-3 font-semibold text-gray-700">Website</th>
                </tr>
              </thead>
              <tbody>
                {companies.map((company) => (
                  <tr key={company.id} className="border-b">
                    <td className="py-3">{company.name}</td>
                    <td className="py-3">{company.industry ?? '—'}</td>
                    <td className="py-3">{company.website ?? '—'}</td>
                  </tr>
                ))}
              </tbody>
            </table>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
