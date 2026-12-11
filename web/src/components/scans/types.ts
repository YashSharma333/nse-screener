import type { Node } from '@/model/tree'
import type { SavedScan } from '@/api/types'

/** What a dashboard card needs, for a library scan or a scan saved in this browser. */
export interface CardScan {
  kind: 'library' | 'mine'
  id: string
  name: string
  description: string
  condition: Node
  /** Rule lines from the API (library scans only; My scans fetch them when expanded). */
  lines?: SavedScan['lines']
  /** Matches at the last run; null or missing means "not run yet". */
  lastCount?: number | null
}
