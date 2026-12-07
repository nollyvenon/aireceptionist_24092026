'use client'

import { useState } from 'react'
import { CopilotPanel } from '@/components/copilot/copilot-panel'
import { Button } from '@/components/ui/button'
import { Input } from '@/components/ui/input'
import { Label } from '@/components/ui/label'
import { ReplyDraftResult, requestReplyDraft } from '@/lib/copilot'

export function ReplyDraftPanel({
  conversationId,
  onUse,
}: {
  conversationId: string
  onUse: (draft: ReplyDraftResult) => void
}) {
  const [instruction, setInstruction] = useState('')

  return (
    <CopilotPanel<ReplyDraftResult>
      title="Reply draft"
      description="A reply written from this thread. Edit it before you send it."
      actionLabel="Draft a reply"
      failureMessage="The draft could not be written. Try again later or write it by hand."
      run={() => requestReplyDraft(conversationId, instruction)}
      controls={
        <div className="space-y-2">
          <Label htmlFor="copilot-instruction">Instruction for the draft (optional)</Label>
          <Input
            id="copilot-instruction"
            value={instruction}
            maxLength={500}
            placeholder="for example: offer a Friday 10am visit"
            onChange={(event) => setInstruction(event.target.value)}
          />
        </div>
      }
      render={(draft) => (
        <div className="space-y-3">
          {draft.channel === 'email' && (
            <p className="text-sm text-gray-900">
              <span className="font-medium">Subject:</span> {draft.subject}
            </p>
          )}
          <p className="whitespace-pre-wrap rounded-md bg-gray-50 p-3 text-sm text-gray-900">{draft.body}</p>
          <p className="text-xs text-gray-500">{draft.note}</p>
          <Button type="button" onClick={() => onUse(draft)}>
            Use this draft
          </Button>
        </div>
      )}
    />
  )
}
