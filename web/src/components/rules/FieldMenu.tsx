import { NumberEditor } from './NumberEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import { daysAgoText, setDaysAgo, wordLabel } from '@/model/catalog'
import type { FieldName, FieldNode, IndexFieldName, IndexNode } from '@/model/tree'

export interface FieldMenuProps {
  catalog: CatalogResponse
  node: FieldNode | IndexNode
  onChange: (node: FieldNode | IndexNode) => void
  /** Words that say which operand this is, for button names: "Left", "Right". */
  side: string
}

/** A price or an index value as words: the field (or index and field) and "n days ago". */
export function FieldMenu({ catalog, node, onChange, side }: FieldMenuProps) {
  const toOptions = (names: string[]) => names.map((n) => ({ value: n, label: wordLabel(n) }))
  return (
    <>
      {node.type === 'index' && (
        <WordMenu
          label={`${side} index`}
          value={node.index}
          text={node.index}
          options={catalog.indexes.map((i) => ({ value: i, label: i }))}
          onSelect={(index) => {
            onChange({ ...node, index })
          }}
        />
      )}
      {node.type === 'field' ? (
        <WordMenu
          label={`${side} field`}
          value={node.name}
          text={wordLabel(node.name)}
          options={toOptions(catalog.fields)}
          onSelect={(name) => {
            onChange({ ...node, name: name as FieldName })
          }}
        />
      ) : (
        <WordMenu
          label={`${side} index field`}
          value={node.name ?? catalog.index_fields[0] ?? ''}
          text={wordLabel(node.name ?? catalog.index_fields[0] ?? '')}
          options={toOptions(catalog.index_fields)}
          onSelect={(name) => {
            onChange({ ...node, name: name as IndexFieldName })
          }}
        />
      )}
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
    </>
  )
}
