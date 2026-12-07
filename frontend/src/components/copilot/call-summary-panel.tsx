'use client'

import { CopilotPanel } from '@/components/copilot/copilot-panel'
import { CallSummaryResult, requestCallSummary } from '@/lib/copilot'

export function CallSummaryPanel({ callId }: { callId: string }) {
  return (
    <CopilotPanel<CallSummaryResult>
      title="Call summary"
      description="A short summary of the transcript, written for review. The call record keeps its own summary."
      actionLabel="Summarize call"
      failureMessage="The summary could not be generated. Try again later."
      run={() => requestCallSummary(callId)}
      render={(result) => (
        <div className="space-y-2">
          <p className="text-gray-900">{result.summary}</p>
          <p className="text-xs text-gray-500">{result.note}</p>
        </div>
      )}
    />
  )
}
