import { ArrowLeftRight } from 'lucide-react'
import { Button } from '@/components/ui/button'
import type { CatalogResponse } from '@/api/types'
import type { FieldName, FieldNode, IndexFieldName, IndexNode } from '@/model/tree'

export interface SourceSwitchProps {
  catalog: CatalogResponse
  node: FieldNode | IndexNode
  onChange: (node: FieldNode | IndexNode) => void
  side: string
}

/** Switches a price operand to an index operand (first catalog index) and back, keeping days_ago. */
export function switchSource(
  node: FieldNode | IndexNode,
  catalog: CatalogResponse,
): FieldNode | IndexNode | null {
  const days = node.days_ago === undefined ? {} : { days_ago: node.days_ago }
  if (node.type === 'field') {
    const index = catalog.indexes[0]
    if (index === undefined) return null
    const name = catalog.index_fields.includes(node.name) ? node.name : catalog.index_fields[0]
    return {
      type: 'index',
      index,
      ...(name === undefined ? {} : { name: name as IndexFieldName }),
      ...days,
    }
  }
  const name =
    node.name !== undefined && catalog.fields.includes(node.name) ? node.name : catalog.fields[0]
  if (name === undefined) return null
  return { type: 'field', name: name as FieldName, ...days }
}

/** The ⇄ control: a button with a name that says which way it switches. */
export function SourceSwitch({ catalog, node, onChange, side }: SourceSwitchProps) {
  const next = switchSource(node, catalog)
  if (next === null) return null
  const to = node.type === 'field' ? 'an index value' : 'a stock price'
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon-sm"
      className="max-sm:size-10"
      aria-label={`${side}: switch to ${to}`}
      title={`Switch to ${to}`}
      onClick={() => {
        onChange(next)
      }}
    >
      <ArrowLeftRight aria-hidden />
    </Button>
  )
}
