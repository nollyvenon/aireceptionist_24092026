import { act, render, RenderResult } from '@testing-library/react'
import type { ReactElement } from 'react'

/**
 * Renders a page and waits until its first effects have settled, including the
 * current-user lookup that gates write controls. Without this, tests query form
 * controls before the role has loaded and find nothing.
 */
export async function renderPage(ui: ReactElement): Promise<RenderResult> {
  let result!: RenderResult
  await act(async () => {
    result = render(ui)
  })
  return result
}
