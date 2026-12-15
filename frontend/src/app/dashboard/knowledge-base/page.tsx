'use client'

import { ChangeEvent, FormEvent, useCallback, useEffect, useState } from 'react'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import api, { errorDetail } from '@/lib/api'
import { canDelete, canWrite } from '@/lib/roles'
import { useCurrentUser } from '@/hooks/useCurrentUser'

interface KnowledgeBaseDoc {
  id: string
  title: string
  document_type: string
  source_url: string | null
  is_indexed: boolean
  tags: string[]
  ai_agent_id: string | null
  created_at: string
}

interface KnowledgeBaseDocList {
  total: number
  page: number
  page_size: number
  items: KnowledgeBaseDoc[]
}

interface AgentOption {
  id: string
  name: string
}

interface AgentList {
  items: AgentOption[]
}

const PAGE_SIZE = 20

const DOCUMENT_TYPES = [
  { value: 'text', label: 'Text' },
  { value: 'faq', label: 'FAQ' },
  { value: 'policy', label: 'Policy' },
  { value: 'website', label: 'Website' },
]

// The server extracts text from these formats, so the browser sends the file as-is.
const FILE_ACCEPT = '.pdf,.docx,.txt,.md'

const formatDate = (value: string): string => {
  const date = new Date(value)
  return Number.isNaN(date.getTime()) ? '-' : date.toLocaleDateString()
}

export default function KnowledgeBasePage() {
  const { role } = useCurrentUser()
  const [docs, setDocs] = useState<KnowledgeBaseDoc[]>([])
  const [total, setTotal] = useState(0)
  const [page, setPage] = useState(1)
  const [loading, setLoading] = useState(true)
  const [listError, setListError] = useState('')
  const [actionError, setActionError] = useState('')
  const [agents, setAgents] = useState<AgentOption[]>([])

  const [title, setTitle] = useState('')
  const [documentType, setDocumentType] = useState('text')
  const [content, setContent] = useState('')
  const [sourceUrl, setSourceUrl] = useState('')
  const [agentId, setAgentId] = useState('')
  const [selectedFile, setSelectedFile] = useState<File | null>(null)
  const [uploading, setUploading] = useState(false)
  const [uploadError, setUploadError] = useState('')
  const [uploadSuccess, setUploadSuccess] = useState('')
  const [fileInputKey, setFileInputKey] = useState(0)

  const [pendingDelete, setPendingDelete] = useState<KnowledgeBaseDoc | null>(null)
  const [deletingId, setDeletingId] = useState<string | null>(null)

  const totalPages = Math.max(1, Math.ceil(total / PAGE_SIZE))
  const agentNames = new Map(agents.map(agent => [agent.id, agent.name]))

  const loadDocs = useCallback(async (targetPage: number) => {
    setLoading(true)
    setListError('')
    try {
      const response = await api.get<KnowledgeBaseDocList>(
        `/v1/knowledge-base?page=${targetPage}&page_size=${PAGE_SIZE}`,
      )
      setDocs(response.data.items || [])
      setTotal(response.data.total || 0)
    } catch (err) {
      setDocs([])
      setTotal(0)
      setListError(errorDetail(err, 'Could not load knowledge base documents.'))
    } finally {
      setLoading(false)
    }
  }, [])

  useEffect(() => {
    loadDocs(page)
  }, [loadDocs, page])

  useEffect(() => {
    api
      .get<AgentList>('/v1/agents?page=1&page_size=100')
      .then(response => setAgents(response.data.items || []))
      .catch(() => setAgents([]))
  }, [])

  useEffect(() => {
    if (!pendingDelete) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.key === 'Escape') {
        setActionError('')
        setPendingDelete(null)
      }
    }
    window.addEventListener('keydown', onKeyDown)
    return () => window.removeEventListener('keydown', onKeyDown)
  }, [pendingDelete])

  const handleFileChange = (event: ChangeEvent<HTMLInputElement>) => {
    setUploadError('')
    setSelectedFile(event.target.files?.[0] ?? null)
  }

  const resetForm = () => {
    setTitle('')
    setDocumentType('text')
    setContent('')
    setSourceUrl('')
    setAgentId('')
    setSelectedFile(null)
    setFileInputKey(key => key + 1)
  }

  const uploadFile = async (trimmedTitle: string, file: File) => {
    const form = new FormData()
    form.append('file', file)
    if (trimmedTitle) form.append('title', trimmedTitle)
    if (agentId) form.append('ai_agent_id', agentId)
    return api.post('/v1/knowledge-base/upload', form)
  }

  const createFromText = async (trimmedTitle: string, trimmedContent: string, trimmedUrl: string) => {
    const payload: Record<string, string> = {
      title: trimmedTitle,
      document_type: documentType,
    }
    if (trimmedContent) payload.content = trimmedContent
    if (trimmedUrl) payload.source_url = trimmedUrl
    if (agentId) payload.ai_agent_id = agentId
    return api.post('/v1/knowledge-base', payload)
  }

  const handleUpload = async (event: FormEvent<HTMLFormElement>) => {
    event.preventDefault()
    setUploadError('')
    setUploadSuccess('')

    const trimmedTitle = title.trim()
    const trimmedContent = content.trim()
    const trimmedUrl = sourceUrl.trim()

    if (selectedFile && trimmedContent) {
      setUploadError('Choose either a file or pasted text, not both.')
      return
    }
    if (!selectedFile) {
      if (!trimmedTitle) {
        setUploadError('Enter a title for the document.')
        return
      }
      if (documentType === 'website' && !trimmedUrl) {
        setUploadError('Enter the website URL to index.')
        return
      }
      if (documentType !== 'website' && !trimmedContent) {
        setUploadError('Enter the document text or choose a file.')
        return
      }
    }

    setUploading(true)
    try {
      if (selectedFile) {
        await uploadFile(trimmedTitle, selectedFile)
        setUploadSuccess(`"${trimmedTitle || selectedFile.name}" was uploaded and its text was extracted.`)
      } else {
        await createFromText(trimmedTitle, trimmedContent, trimmedUrl)
        setUploadSuccess(`"${trimmedTitle}" was added to the knowledge base.`)
      }
      resetForm()
      if (page !== 1) {
        setPage(1)
      } else {
        await loadDocs(1)
      }
    } catch (err) {
      setUploadError(errorDetail(err, 'Could not upload the document.'))
    } finally {
      setUploading(false)
    }
  }

  const handleConfirmDelete = async (doc: KnowledgeBaseDoc) => {
    setDeletingId(doc.id)
    setActionError('')
    try {
      await api.delete(`/v1/knowledge-base/${doc.id}`)
      setPendingDelete(null)
      const remainingOnPage = docs.length - 1
      if (remainingOnPage === 0 && page > 1) {
        setPage(page - 1)
      } else {
        await loadDocs(page)
      }
    } catch (err) {
      setActionError(errorDetail(err, 'Could not delete the document.'))
    } finally {
      setDeletingId(null)
    }
  }

  const closeDeleteDialog = () => {
    setActionError('')
    setPendingDelete(null)
  }

  return (
    <div>
      <div className="flex justify-between items-center mb-8">
        <h1 className="text-3xl font-bold text-gray-900">Knowledge Base</h1>
      </div>

      {canWrite(role) && (
      <Card className="bg-white mb-6">
        <CardHeader>
          <CardTitle>Upload a document</CardTitle>
        </CardHeader>
        <CardContent>
          <form onSubmit={handleUpload} className="space-y-4" aria-label="Upload document">
            <div>
              <Label htmlFor="kb-title">Title</Label>
              <Input
                id="kb-title"
                value={title}
                onChange={e => setTitle(e.target.value)}
                placeholder="Opening hours"
                maxLength={500}
              />
            </div>

            <div>
              <Label htmlFor="kb-file">Document file (.pdf, .docx, .txt, .md)</Label>
              <input
                key={fileInputKey}
                id="kb-file"
                type="file"
                accept={FILE_ACCEPT}
                onChange={handleFileChange}
                className="block w-full text-sm text-gray-700"
              />
              {selectedFile && (
                <p className="mt-1 text-xs text-gray-500">
                  {selectedFile.name}. The file type is detected from its extension.
                </p>
              )}
            </div>

            {!selectedFile && (
              <div>
                <Label htmlFor="kb-type">Document type</Label>
                <select
                  id="kb-type"
                  value={documentType}
                  onChange={e => setDocumentType(e.target.value)}
                  className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                >
                  {DOCUMENT_TYPES.map(type => (
                    <option key={type.value} value={type.value}>{type.label}</option>
                  ))}
                </select>
              </div>
            )}

            {!selectedFile && (
              <div>
                <Label htmlFor="kb-content">Document text</Label>
                <textarea
                  id="kb-content"
                  value={content}
                  onChange={e => setContent(e.target.value)}
                  rows={6}
                  className="flex w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
                  placeholder="Paste the information the AI receptionist should know"
                />
              </div>
            )}

            {!selectedFile && (
              <div>
                <Label htmlFor="kb-url">Source URL (optional)</Label>
                <Input
                  id="kb-url"
                  type="url"
                  value={sourceUrl}
                  onChange={e => setSourceUrl(e.target.value)}
                  placeholder="https://example.com/faq"
                />
              </div>
            )}

            <div>
              <Label htmlFor="kb-agent">Linked AI agent</Label>
              <select
                id="kb-agent"
                value={agentId}
                onChange={e => setAgentId(e.target.value)}
                className="flex h-10 w-full rounded-md border border-input bg-background px-3 py-2 text-sm"
              >
                <option value="">All agents</option>
                {agents.map(agent => (
                  <option key={agent.id} value={agent.id}>{agent.name}</option>
                ))}
              </select>
            </div>

            {uploadError && (
              <p role="alert" className="text-sm text-red-600">{uploadError}</p>
            )}
            {uploadSuccess && (
              <p role="status" className="text-sm text-green-700">{uploadSuccess}</p>
            )}

            <Button type="submit" disabled={uploading} className="bg-blue-600 hover:bg-blue-700">
              {uploading ? 'Uploading...' : 'Upload document'}
            </Button>
          </form>
        </CardContent>
      </Card>
      )}

      <Card className="bg-white">
        <CardHeader>
          <CardTitle>Documents</CardTitle>
        </CardHeader>
        <CardContent>
          {actionError && !pendingDelete && (
            <p role="alert" className="mb-4 text-sm text-red-600">{actionError}</p>
          )}

          {loading ? (
            <p className="text-center py-8 text-gray-500">Loading documents...</p>
          ) : listError ? (
            <div className="text-center py-8">
              <p role="alert" className="text-red-600 mb-4">{listError}</p>
              <Button onClick={() => loadDocs(page)} className="bg-blue-600 hover:bg-blue-700">Try again</Button>
            </div>
          ) : docs.length === 0 ? (
            <p className="text-center py-8 text-gray-500">No documents yet. Upload one to get started.</p>
          ) : (
            <>
              <div className="overflow-x-auto">
                <table className="w-full text-sm">
                  <thead className="border-b">
                    <tr className="text-left">
                      <th className="pb-3 font-semibold text-gray-700">Title</th>
                      <th className="pb-3 font-semibold text-gray-700">Type</th>
                      <th className="pb-3 font-semibold text-gray-700">Linked agent</th>
                      <th className="pb-3 font-semibold text-gray-700">Indexed</th>
                      <th className="pb-3 font-semibold text-gray-700">Created</th>
                      <th className="pb-3 font-semibold text-gray-700">Actions</th>
                    </tr>
                  </thead>
                  <tbody>
                    {docs.map(doc => (
                      <tr key={doc.id} className="border-b hover:bg-gray-50">
                        <td className="py-3">
                          <span className="font-medium text-gray-900">{doc.title}</span>
                          {doc.source_url && (
                            <span className="block text-xs text-gray-500 truncate max-w-xs">{doc.source_url}</span>
                          )}
                        </td>
                        <td className="py-3">{doc.document_type}</td>
                        <td className="py-3">
                          {doc.ai_agent_id ? (agentNames.get(doc.ai_agent_id) ?? 'Unknown agent') : 'All agents'}
                        </td>
                        <td className="py-3">{doc.is_indexed ? 'Yes' : 'Pending'}</td>
                        <td className="py-3">{formatDate(doc.created_at)}</td>
                        <td className="py-3">
                          {canDelete(role) && (
                          <Button
                            variant="outline"
                            onClick={() => {
                              setActionError('')
                              setPendingDelete(doc)
                            }}
                          >
                            Delete
                          </Button>
                          )}
                        </td>
                      </tr>
                    ))}
                  </tbody>
                </table>
              </div>

              <div className="flex items-center justify-between mt-6 text-sm text-gray-600">
                <span>Page {page} of {totalPages} ({total} total)</span>
                <div className="flex gap-2">
                  <Button variant="outline" onClick={() => setPage(p => p - 1)} disabled={page <= 1}>
                    Previous
                  </Button>
                  <Button variant="outline" onClick={() => setPage(p => p + 1)} disabled={page >= totalPages}>
                    Next
                  </Button>
                </div>
              </div>
            </>
          )}
        </CardContent>
      </Card>

      {pendingDelete && (
        <div className="fixed inset-0 z-50 flex items-center justify-center bg-black/40 p-4">
          <div
            role="dialog"
            aria-modal="true"
            aria-labelledby="kb-delete-title"
            className="w-full max-w-md rounded-lg bg-white p-6 shadow-lg"
          >
            <h2 id="kb-delete-title" className="text-lg font-semibold text-gray-900">Delete document?</h2>
            <p className="mt-2 text-sm text-gray-600">
              &quot;{pendingDelete.title}&quot; will be removed from the knowledge base. This cannot be undone.
            </p>
            {actionError && (
              <p role="alert" className="mt-4 text-sm text-red-600">{actionError}</p>
            )}
            <div className="mt-6 flex justify-end gap-2">
              <Button
                variant="outline"
                onClick={closeDeleteDialog}
                disabled={deletingId === pendingDelete.id}
              >
                Cancel
              </Button>
              <Button
                onClick={() => handleConfirmDelete(pendingDelete)}
                disabled={deletingId === pendingDelete.id}
                className="bg-red-600 hover:bg-red-700"
              >
                {deletingId === pendingDelete.id ? 'Deleting...' : 'Delete'}
              </Button>
            </div>
          </div>
        </div>
      )}
    </div>
  )
}
