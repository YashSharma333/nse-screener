import type { ReactNode } from 'react'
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
  /** Glued to the last word in the same nowrap unit (the price/index switch). */
  after?: ReactNode
  /** Opens the cross-category operand picker directly from the field menu. */
  onSwitchType?: () => void
}

/** A price or an index value as words: "Daily" or "n day ago" first, then the index (if any) and the field. */
export function FieldMenu({ catalog, node, onChange, side, after, onSwitchType }: FieldMenuProps) {
  const toOptions = (names: string[]) => names.map((n) => ({ value: n, label: wordLabel(n) }))
  const unit = 'inline-flex items-center whitespace-nowrap'
  const fieldWord =
    node.type === 'field' ? (
      <WordMenu
        label={`${side} field`}
        value={node.name}
        text={wordLabel(node.name)}
        options={toOptions(catalog.fields)}
        onSelect={(name) => {
          onChange({ ...node, name: name as FieldName })
        }}
        onSwitchType={onSwitchType}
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
        onSwitchType={onSwitchType}
      />
    )
  const day = <DayEditor node={node} side={side} onChange={onChange} />
  // Unbreakable units: the day word never sits alone, and the switch stays with the field word.
  if (node.type === 'field') {
    return (
      <span data-testid="field-unit" className={unit}>
        {day} {fieldWord}
        {after}
      </span>
    )
  }
  return (
    <>
      <span data-testid="field-unit" className={unit}>
        {day}{' '}
        <WordMenu
          label={`${side} index`}
          value={node.index}
          text={node.index}
          options={catalog.indexes.map((i) => ({ value: i, label: i }))}
          onSelect={(index) => {
            onChange({ ...node, index })
          }}
        />
      </span>{' '}
      <span data-testid="field-unit" className={unit}>
        {fieldWord}
        {after}
      </span>
    </>
  )
}
