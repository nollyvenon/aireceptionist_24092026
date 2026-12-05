'use client'

import { CopilotPanel } from '@/components/copilot/copilot-panel'
import { NextActionsResult, SuggestionChannel, requestNextActions } from '@/lib/copilot'

const CHANNEL_LABELS: Record<SuggestionChannel, string> = {
  call: 'Call',
  sms: 'Text message',
  email: 'Email',
  task: 'Task',
  none: 'No channel',
}

export function NextActionsPanel({ kind, id }: { kind: 'leads' | 'deals'; id: string }) {
  return (
    <CopilotPanel<NextActionsResult>
      title="Next best action"
      description="Suggested next steps from this record's facts. Nothing is changed or sent."
      actionLabel="Suggest next steps"
      failureMessage="Suggestions could not be generated. Try again later."
      run={() => requestNextActions(kind, id)}
      render={(result) => (
        <div className="space-y-3">
          {result.suggestions.length === 0 ? (
            <p className="text-sm text-gray-500">No suggestions for this record.</p>
          ) : (
            <ol className="space-y-3">
              {result.suggestions.map((suggestion, index) => (
                <li key={`${index}-${suggestion.title}`} className="rounded-md border p-3">
                  <p className="font-medium text-gray-900">{suggestion.title}</p>
                  <p className="text-xs uppercase tracking-wide text-gray-500">{CHANNEL_LABELS[suggestion.channel]}</p>
                  <p className="mt-1 text-sm text-gray-700">{suggestion.rationale}</p>
                </li>
              ))}
            </ol>
          )}
          <p className="text-xs text-gray-500">{result.note}</p>
        </div>
      )}
    />
  )
}
