import type { GroupMode } from './tree'

/** What each group mode means, from the backend (src/conditions/nodes.py). */
export const MODE_LABELS: Record<GroupMode, string> = {
  all: 'All of these',
  any: 'At least 1 of these',
  any_1: 'Exactly 1 of these',
  any_2: 'At least 2 of these',
}
