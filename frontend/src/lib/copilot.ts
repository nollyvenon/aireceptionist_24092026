/**
 * AI copilot requests. Every call returns text for a person to read: nothing here changes a record or sends a message.
 */
import api from '@/lib/api'

export type SuggestionChannel = 'call' | 'sms' | 'email' | 'task' | 'none'

export type NextActionSuggestion = {
  title: string
  rationale: string
  channel: SuggestionChannel
}

export type NextActionsResult = {
  suggestions: NextActionSuggestion[]
  note: string
}

export type CallSummaryResult = {
  summary: string
  note: string
}

export type ReplyDraftResult = {
  channel: 'sms' | 'email' | 'whatsapp'
  subject: string
  body: string
  note: string
}

export function requestNextActions(kind: 'leads' | 'deals', id: string): Promise<NextActionsResult> {
  return api.post(`/v1/copilot/${kind}/${id}/next-actions`).then((response) => response.data)
}

export function requestCallSummary(callId: string): Promise<CallSummaryResult> {
  return api.post(`/v1/copilot/calls/${callId}/summary`).then((response) => response.data)
}

export function requestReplyDraft(conversationId: string, instruction?: string): Promise<ReplyDraftResult> {
  const body = instruction && instruction.trim() ? { instruction: instruction.trim() } : undefined
  return api.post(`/v1/copilot/conversations/${conversationId}/reply-draft`, body).then((response) => response.data)
}
