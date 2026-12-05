'use client'

import { FormEvent, useCallback, useEffect, useState } from 'react'
import { ReplyDraftPanel } from '@/components/copilot/reply-draft-panel'
import { isFeatureEnabled } from '@/lib/features'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import api, { errorDetail } from '@/lib/api'

type Conversation = {
  id: string
  contact_id: string
  contact_name: string
  channel: string
  status: 'open' | 'closed'
  priority: 'normal' | 'high'
  unread_count: number
  last_message_at: string | null
}

type Message = {
  id: string
  direction: 'inbound' | 'outbound' | 'note'
  channel: string
  status: string
  body: string
  error: string | null
  created_at: string | null
}

type Thread = Conversation & { messages: Message[] }

type Queue = 'all' | 'unassigned' | 'mine'

const DIRECTION_LABEL: Record<Message['direction'], string> = {
  inbound: 'Contact',
  outbound: 'Sent',
  note: 'Internal note',
}

export default function InboxPage() {
  const [conversations, setConversations] = useState<Conversation[]>([])
  const [selectedId, setSelectedId] = useState<string | null>(null)
  const [thread, setThread] = useState<Thread | null>(null)
  const [reply, setReply] = useState('')
  const [note, setNote] = useState('')
  const [unreadOnly, setUnreadOnly] = useState(false)
  const [queue, setQueue] = useState<Queue>('all')
  const [message, setMessage] = useState('')
  const [error, setError] = useState('')
  const copilotEnabled = isFeatureEnabled('copilot')

  const loadList = useCallback(async () => {
    // The "all" queue is the default, so it is not sent; the request stays the same as before queues existed.
    const response = await api.get('/v1/conversations', {
      params: { page_size: 100, unread_only: unreadOnly, ...(queue === 'all' ? {} : { queue }) },
    })
    setConversations(response.data.items)
  }, [unreadOnly, queue])

  const loadThread = useCallback(async (id: string) => {
    const response = await api.get(`/v1/conversations/${id}`)
    setThread(response.data)
  }, [])

  useEffect(() => {
    loadList().catch((err) => setError(errorDetail(err, 'Conversations could not be loaded.')))
  }, [loadList])

  useEffect(() => {
    if (!selectedId) return
    loadThread(selectedId)
      .then(() => api.post(`/v1/conversations/${selectedId}/read`))
      .then(() => loadList())
      .catch((err) => setError(errorDetail(err, 'The conversation could not be opened.')))
  }, [selectedId, loadThread, loadList])

  const sendReply = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedId || !reply.trim()) return
    setError('')
    setMessage('')
    try {
      const response = await api.post(`/v1/conversations/${selectedId}/messages`, { body: reply })
      setReply('')
      setMessage(
        response.data.status === 'failed'
          ? `The message was not sent: ${response.data.error}`
          : 'Message sent.',
      )
      await loadThread(selectedId)
    } catch (err) {
      setError(errorDetail(err, 'The message could not be sent.'))
    }
  }

  const addNote = async (event: FormEvent) => {
    event.preventDefault()
    if (!selectedId || !note.trim()) return
    setError('')
    try {
      await api.post(`/v1/conversations/${selectedId}/notes`, { body: note })
      setNote('')
      await loadThread(selectedId)
    } catch (err) {
      setError(errorDetail(err, 'The note could not be saved.'))
    }
  }

  const setStatus = async (status: 'open' | 'closed') => {
    if (!selectedId) return
    setError('')
    try {
      await api.patch(`/v1/conversations/${selectedId}`, { status })
      await loadThread(selectedId)
      await loadList()
    } catch (err) {
      setError(errorDetail(err, 'The conversation could not be updated.'))
    }
  }

  return (
    <div className="grid gap-6 lg:grid-cols-[320px_1fr]">
      <Card>
        <CardHeader>
          <CardTitle>Inbox</CardTitle>
        </CardHeader>
        <CardContent className="space-y-3">
          <div>
            <label htmlFor="inbox-queue" className="text-sm font-medium">Queue</label>
            <select
              id="inbox-queue"
              className="mt-1 w-full rounded border p-2 text-sm"
              value={queue}
              onChange={(e) => setQueue(e.target.value as Queue)}
            >
              <option value="all">All conversations</option>
              <option value="unassigned">Unassigned</option>
              <option value="mine">Assigned to me</option>
            </select>
          </div>
          <label className="flex items-center gap-2 text-sm">
            <input
              type="checkbox"
              checked={unreadOnly}
              onChange={(e) => setUnreadOnly(e.target.checked)}
            />
            Unread only
          </label>
          {conversations.length === 0 && <p className="text-sm text-gray-500">No conversations yet.</p>}
          <ul className="divide-y" aria-label="Conversations">
            {conversations.map((conversation) => (
              <li key={conversation.id}>
                <button
                  type="button"
                  onClick={() => setSelectedId(conversation.id)}
                  aria-current={selectedId === conversation.id ? 'true' : undefined}
                  className="w-full py-2 text-left hover:bg-gray-50"
                >
                  <span className="font-medium">{conversation.contact_name}</span>
                  <span className="ml-2 text-xs uppercase text-gray-500">{conversation.channel}</span>
                  {conversation.unread_count > 0 && (
                    <span className="ml-2 rounded bg-blue-600 px-2 text-xs text-white">
                      {conversation.unread_count}
                    </span>
                  )}
                  {conversation.status === 'closed' && (
                    <span className="ml-2 text-xs text-gray-500">closed</span>
                  )}
                </button>
              </li>
            ))}
          </ul>
        </CardContent>
      </Card>

      <Card>
        <CardHeader>
          <CardTitle>{thread ? thread.contact_name : 'Select a conversation'}</CardTitle>
        </CardHeader>
        <CardContent className="space-y-4">
          {error && <p role="alert" className="text-sm text-red-600">{error}</p>}
          {message && <p role="status" className="text-sm text-green-700">{message}</p>}
          {thread && (
            <>
              <div className="flex gap-2">
                {thread.status === 'open' ? (
                  <Button variant="outline" onClick={() => setStatus('closed')}>Close conversation</Button>
                ) : (
                  <Button variant="outline" onClick={() => setStatus('open')}>Reopen conversation</Button>
                )}
              </div>
              <ol className="space-y-2" aria-label="Messages">
                {thread.messages.map((item) => (
                  <li key={item.id} className="rounded border p-2">
                    <div className="text-xs text-gray-500">
                      {DIRECTION_LABEL[item.direction]} · {item.channel} · {item.status}
                    </div>
                    <p className="whitespace-pre-wrap text-sm">{item.body}</p>
                    {item.error && <p className="text-xs text-red-600">{item.error}</p>}
                  </li>
                ))}
              </ol>
              <form onSubmit={sendReply} className="space-y-2">
                <label htmlFor="reply" className="text-sm font-medium">Reply</label>
                <textarea
                  id="reply"
                  className="w-full rounded border p-2 text-sm"
                  rows={3}
                  maxLength={1600}
                  value={reply}
                  onChange={(e) => setReply(e.target.value)}
                />
                <Button type="submit" disabled={!reply.trim() || thread.status !== 'open'}>Send reply</Button>
              </form>
              {copilotEnabled && selectedId && (
                <ReplyDraftPanel
                  key={selectedId}
                  conversationId={selectedId}
                  onUse={(draft) => setReply(draft.body)}
                />
              )}
              <form onSubmit={addNote} className="space-y-2">
                <label htmlFor="note" className="text-sm font-medium">Internal note (never sent)</label>
                <textarea
                  id="note"
                  className="w-full rounded border p-2 text-sm"
                  rows={2}
                  value={note}
                  onChange={(e) => setNote(e.target.value)}
                />
                <Button type="submit" variant="outline" disabled={!note.trim()}>Add note</Button>
              </form>
            </>
          )}
        </CardContent>
      </Card>
    </div>
  )
}
