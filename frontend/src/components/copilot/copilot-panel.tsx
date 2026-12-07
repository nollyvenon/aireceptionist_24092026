'use client'

import { ReactNode, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Card, CardContent, CardHeader, CardTitle } from '@/components/ui/card'
import { errorDetail } from '@/lib/api'

type PanelState<T> =
  | { status: 'idle' }
  | { status: 'loading' }
  | { status: 'error'; message: string }
  | { status: 'ready'; result: T }

export type CopilotPanelProps<T> = {
  title: string
  description: string
  actionLabel: string
  failureMessage: string
  run: () => Promise<T>
  render: (result: T) => ReactNode
  controls?: ReactNode
}

/**
 * A staff-facing copilot card: one action, a visible working state, the server's own refusal message when
 * there is one, and the result. The parent gives each record its own key so a result never carries over
 * to another record.
 */
export function CopilotPanel<T>({
  title,
  description,
  actionLabel,
  failureMessage,
  run,
  render,
  controls,
}: CopilotPanelProps<T>) {
  const [state, setState] = useState<PanelState<T>>({ status: 'idle' })

  const generate = async () => {
    setState({ status: 'loading' })
    try {
      const result = await run()
      setState({ status: 'ready', result })
    } catch (err) {
      setState({ status: 'error', message: errorDetail(err, failureMessage) })
    }
  }

  return (
    <Card className="bg-white">
      <CardHeader>
        <CardTitle>{title}</CardTitle>
        <p className="text-sm text-gray-600">{description}</p>
      </CardHeader>
      <CardContent className="space-y-4">
        {controls}
        <Button type="button" variant="outline" onClick={generate} disabled={state.status === 'loading'}>
          {state.status === 'loading' ? 'Working…' : actionLabel}
        </Button>
        {state.status === 'error' && (
          <p role="alert" className="text-sm text-red-600">
            {state.message}
          </p>
        )}
        {state.status === 'ready' && render(state.result)}
      </CardContent>
    </Card>
  )
}
