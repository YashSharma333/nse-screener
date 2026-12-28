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
import { opLabel } from '@/model/catalog'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import type { Path } from '@/model/paths'
import type { CompareNode, CompareOp, MathOp, Node } from '@/model/tree'

export type RuleStage = 'op' | 'right' | 'done'

export interface RuleLineProps {
  catalog: CatalogResponse
  path: Path
  node: CompareNode
  /** Progressive build step for newly added rules ('op' -> 'right' -> 'done'). Defaults to 'done'. */
  stage?: RuleStage
  onStageChange?: (next: RuleStage) => void
  /** Called with the path and the whole changed compare; the caller applies `replaceAt`. */
  onChange: (path: Path, node: CompareNode) => void
}

interface OperandProps {
  catalog: CatalogResponse
  node: Node
  side: string
  nested?: boolean
  onChange: (node: Node) => void
}

/** Exported editable numeric operand (price, index, indicator, window, math, number). */
export function OperandBody({ catalog, node, side, nested = false, onChange }: OperandProps) {
  const [switchOpen, setSwitchOpen] = useState(false)
  const renderChild = (
    child: Node,
    childSide: string,
    onChangeChild: (next: Node) => void,
    isNested = false,
  ) => (
    <OperandBody
      catalog={catalog}
      node={child}
      side={childSide}
      nested={isNested}
      onChange={onChangeChild}
    />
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
          bracketed={nested}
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

function SelectOperationPrompt({
  catalog,
  onMath,
  onCompare,
}: {
  catalog: CatalogResponse
  onMath: (op: MathOp) => void
  onCompare: (op: CompareOp) => void
}) {
  const [open, setOpen] = useState(true)
  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="sm"
          className="h-8 border-dashed font-normal text-muted-foreground hover:text-foreground max-sm:min-h-10"
        >
          Select an operation
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-60 p-2">
        <div className="grid gap-2">
          <div className="grid gap-1">
            <span className="px-1 text-xs font-medium text-muted-foreground">
              Arithmetic Operations
            </span>
            <div className="grid gap-0.5">
              {(catalog.math_ops as MathOp[]).map((op) => (
                <button
                  key={op}
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    onMath(op)
                  }}
                  className="rounded-md px-2 py-1.5 text-left font-mono text-sm hover:bg-muted"
                >
                  {op}
                </button>
              ))}
            </div>
          </div>
          <div className="grid gap-0.5 border-t pt-1.5">
            <span className="px-1 text-xs font-medium text-muted-foreground">
              Comparison Operations
            </span>
            {(catalog.compare_ops as CompareOp[]).map((op) => (
              <button
                key={op}
                type="button"
                onClick={() => {
                  setOpen(false)
                  onCompare(op)
                }}
                className="rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted"
              >
                {opLabel(op)}
              </button>
            ))}
          </div>
        </div>
      </PopoverContent>
    </Popover>
  )
}

/** One compare as a compact line of clickable words with progressive 'op' -> 'right' -> 'done' creation. */
export function RuleLine({
  catalog,
  path,
  node,
  stage = 'done',
  onStageChange,
  onChange,
}: RuleLineProps) {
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

  if (stage === 'op') {
    return (
      <span
        className="inline-flex max-w-full flex-wrap items-center gap-x-1 gap-y-1"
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
        <SelectOperationPrompt
          catalog={catalog}
          onMath={(op) => {
            wrapMath('left', op)
          }}
          onCompare={(op) => {
            setCompare(op)
            onStageChange?.('right')
          }}
        />
      </span>
    )
  }

  if (stage === 'right') {
    return (
      <span
        className="inline-flex max-w-full flex-wrap items-center gap-x-1 gap-y-1"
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
        <OperatorMenu catalog={catalog} op={node.op} onChange={setCompare} />
        <OperandPicker
          catalog={catalog}
          side="Right"
          triggerText="Select an operand"
          onPick={(right) => {
            onChange(path, { ...node, right })
            onStageChange?.('done')
          }}
        />
      </span>
    )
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
