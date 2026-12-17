import { useQueryClient } from '@tanstack/react-query'
import { useCallback } from 'react'
import { useHealth } from './hooks'
import {
  MAX_ATTEMPTS,
  useRetryingPost,
  type RetryingPostState,
  type ScanPhase,
} from './useRetryingPost'
import type { ScanResponse } from './types'
import type { Node } from '@/model/tree'

export { MAX_ATTEMPTS }
export type { ScanPhase }

export interface ScanState extends RetryingPostState<ScanResponse> {
  /** The day of `result`. */
  dataDate?: string
}

/**
 * Runs POST /api/scan by hand (see `useRetryingPost`: 429 waits Retry-After seconds and retries,
 * at most MAX_ATTEMPTS POSTs in all).
 */
export function useScan(): {
  run(condition: Node): void
  cancel(): void
  state: ScanState
  stale: boolean
} {
  const queryClient = useQueryClient()
  const onDone = useCallback(() => {
    // A cached health answer may be 60 s old: refetch so it cannot flag a false stale.
    void queryClient.invalidateQueries({ queryKey: ['health'] })
  }, [queryClient])
  const { run, cancel, state } = useRetryingPost<Node, ScanResponse>({
    path: '/api/scan',
    body: (condition) => ({ condition }),
    onDone,
  })

  const health = useHealth()
  const dataDate = state.result?.day
  const current = health.data?.data_date
  // Never compare while health is loading or has no date.
  const stale =
    dataDate !== undefined && current !== undefined && current !== null && current !== dataDate

  return { run, cancel, stale, state: { ...state, dataDate } }
}
