import { FieldMenu } from './FieldMenu'
import { IndicatorParams } from './IndicatorParams'
import { NumberEditor } from './NumberEditor'
import { OperatorMenu } from './OperatorMenu'
import { SourceSwitch } from './SourceSwitch'
import type { CatalogResponse } from '@/api/types'
import { describeOperand } from '@/model/catalog'
import type { Path } from '@/model/paths'
import type { CompareNode, Node } from '@/model/tree'

export interface RuleLineProps {
  catalog: CatalogResponse
  path: Path
  node: CompareNode
  /** Called with the path and the whole changed compare; the caller applies `replaceAt`. */
  onChange: (path: Path, node: CompareNode) => void
}

interface OperandProps {
  catalog: CatalogResponse
  node: Node
  side: string
  onChange: (node: Node) => void
}

function Operand({ catalog, node, side, onChange }: OperandProps) {
  switch (node.type) {
    case 'number':
      return (
        <NumberEditor
          value={node.value}
          label={`${side} number`}
          onApply={(value) => {
            onChange({ type: 'number', value })
          }}
        />
      )
    case 'field':
    case 'index':
      return (
        <>
          <FieldMenu catalog={catalog} node={node} side={side} onChange={onChange} />
          <SourceSwitch catalog={catalog} node={node} side={side} onChange={onChange} />
        </>
      )
    case 'indicator':
      return <IndicatorParams catalog={catalog} node={node} side={side} onChange={onChange} />
    default:
      // window, math and func are shown as text for now; editing them comes with the "+" picker
      return <span className="px-1.5 text-sm">{describeOperand(node, catalog)}</span>
  }
}

/** One compare as a line of clickable words: left operand, operator, right operand (wraps at 375 px). */
export function RuleLine({ catalog, path, node, onChange }: RuleLineProps) {
  return (
    <span
      className="inline-flex flex-wrap items-center gap-x-0.5 gap-y-1"
      role="group"
      aria-label={`Rule ${path === '' ? '' : path}`.trim()}
    >
      <Operand
        catalog={catalog}
        node={node.left}
        side="Left"
        onChange={(left) => {
          onChange(path, { ...node, left })
        }}
      />
      <OperatorMenu
        catalog={catalog}
        op={node.op}
        onChange={(op) => {
          onChange(path, { ...node, op })
        }}
      />
      <Operand
        catalog={catalog}
        node={node.right}
        side="Right"
        onChange={(right) => {
          onChange(path, { ...node, right })
        }}
      />
    </span>
  )
}
