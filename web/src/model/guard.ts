import type { Node } from './tree'

/**
 * True when the page holds edits that were not stored: `saved` is the tree last written to My scans
 * (or the tree the page opened with), `current` is what is on screen. `null` means there is no
 * baseline to compare with, so there is nothing to warn about.
 */
export function shouldWarnOnLeave(saved: Node | null, current: Node): boolean {
  if (saved === null || saved === current) return false
  return JSON.stringify(saved) !== JSON.stringify(current)
}
