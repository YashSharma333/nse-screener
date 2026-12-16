import { DayEditor } from './DayEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import { wordLabel } from '@/model/catalog'
import type { FieldName, FieldNode, IndexFieldName, IndexNode } from '@/model/tree'

export interface FieldMenuProps {
  catalog: CatalogResponse
  node: FieldNode | IndexNode
  onChange: (node: FieldNode | IndexNode) => void
  /** Words that say which operand this is, for button names: "Left", "Right". */
  side: string
}

/** A price or an index value as words: "Daily" or "n day ago" first, then the index (if any) and the field. */
export function FieldMenu({ catalog, node, onChange, side }: FieldMenuProps) {
  const toOptions = (names: string[]) => names.map((n) => ({ value: n, label: wordLabel(n) }))
  return (
    <>
      <DayEditor node={node} side={side} onChange={onChange} />{' '}
      {node.type === 'index' && (
        <>
          <WordMenu
            label={`${side} index`}
            value={node.index}
            text={node.index}
            options={catalog.indexes.map((i) => ({ value: i, label: i }))}
            onSelect={(index) => {
              onChange({ ...node, index })
            }}
          />{' '}
        </>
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
    </>
  )
}
