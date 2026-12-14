import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import { opLabel } from '@/model/catalog'
import type { CompareOp } from '@/model/tree'

export interface OperatorMenuProps {
  catalog: CatalogResponse
  op: CompareOp
  onChange: (op: CompareOp) => void
}

/** The operator word: "Greater than", "Crossed above"... from `catalog.compare_ops`. */
export function OperatorMenu({ catalog, op, onChange }: OperatorMenuProps) {
  return (
    <WordMenu
      label="Operator"
      value={op}
      text={opLabel(op)}
      options={catalog.compare_ops.map((o) => ({ value: o, label: opLabel(o) }))}
      onSelect={(v) => {
        onChange(v as CompareOp)
      }}
    />
  )
}
