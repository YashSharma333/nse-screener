import type { GroupMode } from './tree'

/** Modes offered in the group header dropdown (legacy `any` stays accepted as `any_1`). */
export const DISPLAY_GROUP_MODES = ['all', 'any_1', 'any_2', 'any_3', 'any_4', 'any_5'] as const

/** Plain labels for the second dropdown in the 2-part group header. */
export const MODE_LABELS: Record<GroupMode, string> = {
  all: 'all',
  any_1: 'any 1',
  any_2: 'any 2',
  any_3: 'any 3',
  any_4: 'any 4',
  any_5: 'any 5',
  any: 'any 1',
}

/** Normalizes the legacy `any` alias to `any_1` for display in the dropdown. */
export function normalizeGroupMode(mode: GroupMode): (typeof DISPLAY_GROUP_MODES)[number] {
  return mode === 'any' ? 'any_1' : mode
}
