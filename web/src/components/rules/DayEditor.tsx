import { NumberEditor } from './NumberEditor'
import { daysAgoText, setDaysAgo } from '@/model/catalog'
import type { FieldNode, IndexNode, IndicatorNode } from '@/model/tree'

export interface DayEditorProps<T extends FieldNode | IndexNode | IndicatorNode> {
  node: T
  onChange: (node: T) => void
  /** "Left" or "Right", for the accessible name "Left days ago". */
  side: string
}

/** The day word that opens an operand: "Daily" or "10 day ago"; click, type a whole number, Enter. */
export function DayEditor<T extends FieldNode | IndexNode | IndicatorNode>({
  node,
  onChange,
  side,
}: DayEditorProps<T>) {
  return (
    <NumberEditor
      value={node.days_ago ?? 0}
      label={`${side} days ago`}
      display={daysAgoText(node.days_ago)}
      integer
      min={0}
      onApply={(days) => {
        onChange(setDaysAgo(node, days))
      }}
    />
  )
}
