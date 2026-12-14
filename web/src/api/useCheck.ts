import { useMemo, useState } from 'react'
import { useCheckLines } from './hooks'
import type { CheckResponse } from './types'
import type { Node } from '@/model/tree'

export type CheckStatus = 'checking' | 'ok' | 'errors'

export interface CheckState {
  status: CheckStatus
  /** Plain-English lines of the last good answer, only while they still fit the rules shown. */
  lines: CheckResponse['lines']
  /** Messages per rule path (never the root). */
  errorsByPath: Record<string, string[]>
  /** Messages about the whole condition (path ""), e.g. "Every rule is switched off". */
  rootErrors: string[]
  /** The first message of any kind, for the Run button's tooltip. */
  firstError: string | null
  /** A quiet note when the check itself could not be made; the page is never blocked by it. */
  notice: string | null
}

const NO_LINES: CheckResponse['lines'] = []

/**
 * What the plain-English text of the rules depends on: the tree without switches, notes, labels and
 * the values of plain numbers. A moved, deleted or changed rule gives another key, so old texts are
 * never shown under the wrong rules; a switch or a number edit keeps them while the new check loads.
 */
function textKey(tree: Node): string {
  return JSON.stringify(tree, function (this: unknown, key: string, value: unknown) {
    if (key === 'enabled' || key === 'note' || key === 'label') return undefined
    if (key === 'value' && (this as { type?: unknown }).type === 'number') return 0
    return value
  })
}

/**
 * Checks the tree with the server about 400 ms after the last edit. Each tree is its own query, so an
 * answer for an older edit that arrives late never replaces the answer for the newest tree.
 * A failed request counts as "ok": a broken check must not stop the user from running a scan.
 */
export function useCheck(tree: Node): CheckState {
  const query = useCheckLines(tree)
  const key = useMemo(() => textKey(tree), [tree])
  const [last, setLast] = useState<{ key: string; answer: CheckResponse } | undefined>(undefined)
  const answer = query.lagging ? undefined : query.data
  // Only a good answer carries texts (an error answer has no lines), and it is kept with its tree's key.
  if (answer?.ok === true && answer !== last?.answer) setLast({ key, answer })

  const failed = !query.lagging && query.isError
  const errors = answer !== undefined && !answer.ok ? answer.errors : []
  const errorsByPath: Record<string, string[]> = {}
  const rootErrors: string[] = []
  for (const e of errors) {
    if (e.path === '') rootErrors.push(e.message)
    else (errorsByPath[e.path] ??= []).push(e.message)
  }
  let status: CheckStatus = 'checking'
  if (failed || answer?.ok === true) status = 'ok'
  else if (answer !== undefined) status = 'errors'
  return {
    status,
    lines: last?.key === key ? last.answer.lines : NO_LINES,
    errorsByPath,
    rootErrors,
    firstError: errors[0]?.message ?? null,
    notice: failed ? 'Could not check the rule just now.' : null,
  }
}
