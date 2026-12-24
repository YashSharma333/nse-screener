import { useState } from 'react'
import { FuncEditor, MathEditor, OperationMenu } from './ExpressionEditor'
import { FieldMenu } from './FieldMenu'
import { IndicatorParams } from './IndicatorParams'
import { NumberEditor } from './NumberEditor'
import { OperandPicker } from './OperandPicker'
import { OperatorMenu } from './OperatorMenu'
import { SourceSwitch } from './SourceSwitch'
import { WindowEditor } from './WindowEditor'
import type { CatalogResponse } from '@/api/types'
import { describeOperand } from '@/model/catalog'
import type { Path } from '@/model/paths'
import type { CompareNode, CompareOp, MathOp, Node } from '@/model/tree'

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

function OperandBody({ catalog, node, side, onChange }: OperandProps) {
  const [switchOpen, setSwitchOpen] = useState(false)
  const renderChild = (child: Node, childSide: string, onChangeChild: (next: Node) => void) => (
    <OperandBody catalog={catalog} node={child} side={childSide} onChange={onChangeChild} />
  )

  switch (node.type) {
    case 'number':
      return (
        <span className="inline-flex items-center whitespace-nowrap">
          <OperandPicker
            catalog={catalog}
            side={side}
            triggerText="Number"
            onPick={onChange}
          />
          <span aria-hidden="true" className="-ml-0.5">
            (
          </span>
          <NumberEditor
            value={node.value}
            label={`${side} number`}
            onApply={(value) => {
              onChange({ type: 'number', value })
            }}
          />
          <span aria-hidden="true" className="-ml-0.5">
            )
          </span>
        </span>
      )
    case 'field':
    case 'index':
      return (
        <FieldMenu
          catalog={catalog}
          node={node}
          side={side}
          onChange={onChange}
          onSwitchType={() => {
            setSwitchOpen(true)
          }}
          after={
            <>
              <SourceSwitch catalog={catalog} node={node} side={side} onChange={onChange} />
              <OperandPicker
                catalog={catalog}
                side={side}
                hideTrigger
                open={switchOpen}
                onOpenChange={setSwitchOpen}
                onPick={onChange}
              />
            </>
          }
        />
      )
    case 'indicator':
      return (
        <span className="inline-flex items-center whitespace-nowrap">
          <IndicatorParams
            catalog={catalog}
            node={node}
            side={side}
            onChange={onChange}
            onSwitchType={() => {
              setSwitchOpen(true)
            }}
            renderSource={(src) =>
              src ? (
                renderChild(src, `${side} source`, (source) => {
                  onChange({ ...node, source })
                })
              ) : null
            }
          />
          <OperandPicker
            catalog={catalog}
            side={side}
            hideTrigger
            open={switchOpen}
            onOpenChange={setSwitchOpen}
            onPick={onChange}
          />
        </span>
      )
    case 'window':
      return (
        <span className="inline-flex items-center whitespace-nowrap">
          <WindowEditor
            catalog={catalog}
            node={node}
            side={side}
            onChange={onChange}
            onSwitchType={() => {
              setSwitchOpen(true)
            }}
            renderSource={renderChild}
          />
          <OperandPicker
            catalog={catalog}
            side={side}
            hideTrigger
            open={switchOpen}
            onOpenChange={setSwitchOpen}
            onPick={onChange}
          />
        </span>
      )
    case 'math':
      return (
        <MathEditor
          catalog={catalog}
          node={node}
          side={side}
          onChange={onChange}
          renderOperand={renderChild}
        />
      )
    case 'func':
      return (
        <FuncEditor
          catalog={catalog}
          node={node}
          side={side}
          onChange={onChange}
          renderOperand={renderChild}
        />
      )
    default:
      return (
        <span className="min-w-0 max-w-full whitespace-normal break-words px-1 text-sm">
          {describeOperand(node, catalog)}
        </span>
      )
  }
}

function Operand(props: OperandProps) {
  return (
    <span
      data-testid="operand"
      role="group"
      aria-label={`${props.side} operand`}
      className="inline-flex min-w-0 max-w-full flex-wrap items-center gap-x-0 gap-y-0.5 whitespace-nowrap"
    >
      <OperandBody {...props} />
    </span>
  )
}

/** One compare as a compact line of clickable words with ±= operation selectors and Bracket(...) nesting. */
export function RuleLine({ catalog, path, node, onChange }: RuleLineProps) {
  const wrapMath = (target: 'left' | 'right', op: MathOp) => {
    const current = node[target]
    const wrapped: Node = {
      type: 'math',
      op,
      left: current,
      right: { type: 'number', value: 1 },
    }
    onChange(path, { ...node, [target]: wrapped })
  }

  const wrapBracket = (target: 'left' | 'right') => {
    const current = node[target]
    const wrapped: Node = {
      type: 'math',
      op: '+',
      left: current,
      right: { type: 'number', value: 0 },
    }
    onChange(path, { ...node, [target]: wrapped })
  }

  const setCompare = (op: CompareOp) => {
    onChange(path, { ...node, op })
  }

  return (
    <span
      className="inline-flex max-w-full flex-wrap items-center gap-x-0.5 gap-y-1 max-sm:gap-x-1"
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
      <OperationMenu
        catalog={catalog}
        label="Left operand"
        onMath={(op) => {
          wrapMath('left', op)
        }}
        onWrapBracket={() => {
          wrapBracket('left')
        }}
        onCompare={setCompare}
      />
      <OperatorMenu catalog={catalog} op={node.op} onChange={setCompare} />
      <Operand
        catalog={catalog}
        node={node.right}
        side="Right"
        onChange={(right) => {
          onChange(path, { ...node, right })
        }}
      />
      <OperationMenu
        catalog={catalog}
        label="Right operand"
        onMath={(op) => {
          wrapMath('right', op)
        }}
        onWrapBracket={() => {
          wrapBracket('right')
        }}
        onCompare={setCompare}
        onRemoveRight={
          node.right.type === 'math'
            ? () => {
                onChange(path, { ...node, right: node.right.type === 'math' ? node.right.left : node.right })
              }
            : undefined
        }
      />
    </span>
  )
}
