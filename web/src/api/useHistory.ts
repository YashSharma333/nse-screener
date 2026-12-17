import { useCallback } from 'react'
import { useRetryingPost, type RetryingPostState } from './useRetryingPost'
import type { HistoryResponse } from './types'
import type { Node } from '@/model/tree'

export type HistoryState = RetryingPostState<HistoryResponse>

interface HistoryRequest {
  condition: Node
  days: number
  series: string[] | null
}

/**
 * Runs POST /api/history by hand: the stock-by-day grid of the last `days` trading days for the
 * given rules and series (`null` = every series). Retries a 429 like a scan.
 */
export function useHistory(): {
  run: (condition: Node, days: number, series: string[] | null) => void
  cancel: () => void
  state: HistoryState
} {
  const { run, cancel, state } = useRetryingPost<HistoryRequest, HistoryResponse>({
    path: '/api/history',
    body: (request) => request,
  })
  const start = useCallback(
    (condition: Node, days: number, series: string[] | null) => {
      run({ condition, days, series })
    },
    [run],
  )
  return { run: start, cancel, state }
}
