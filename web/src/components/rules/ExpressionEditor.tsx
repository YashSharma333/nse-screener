import { useState, type ReactNode } from 'react'
import { WordButton } from './WordButton'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { opLabel, wordLabel } from '@/model/catalog'
import type { CompareOp, FuncNode, FunctionName, MathNode, MathOp, Node } from '@/model/tree'

export interface OperationMenuProps {
  catalog: CatalogResponse
  /** Shown on the button tooltip and accessible name, e.g. "Left operand". */
  label: string
  /** Wraps this operand in `<operand> <op> <right>`. */
  onMath: (op: MathOp) => void
  /** Wraps this operand in `Bracket( <operand> + 0 )` (actually `<operand>` inside a math group). */
  onWrapBracket: () => void
  /** Available on top-level rule operands to change the comparison / cross operator. */
  onCompare?: (op: CompareOp) => void
  /** Available when this operand sits inside a math expression or on the right side of a rule. */
  onRemoveRight?: () => void
}

/**
 * The `±=` button placed next to every operand: opens "Select an operation"
 * with Remove all on right, Arithmetic (+ - * /), Comparison ops, Cross ops, and Bracket wrapping.
 */
export function OperationMenu({
  catalog,
  label,
  onMath,
  onWrapBracket,
  onCompare,
  onRemoveRight,
}: OperationMenuProps) {
  const [open, setOpen] = useState(false)
  const compareOps = (catalog.compare_ops as CompareOp[]).filter(
    (op) => !op.startsWith('crossed_'),
  )
  const crossOps = (catalog.compare_ops as CompareOp[]).filter((op) => op.startsWith('crossed_'))

  return (
    <Popover open={open} onOpenChange={setOpen}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="xs"
          aria-label={`Select an operation for ${label}`}
          title="Select an operation"
          className="min-h-8 px-1 font-mono text-xs text-muted-foreground hover:text-foreground max-sm:min-h-10 max-sm:px-2"
        >
          ±=
        </Button>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-60 p-2">
        <div className="grid gap-2">
          <p className="px-1 text-xs font-medium text-muted-foreground">Select an operation</p>
          {onRemoveRight !== undefined && (
            <button
              type="button"
              onClick={() => {
                setOpen(false)
                onRemoveRight()
              }}
              className="rounded-md px-2 py-1.5 text-left text-sm text-destructive hover:bg-muted"
            >
              Remove all on right
            </button>
          )}
          <div className="grid gap-1">
            <span className="px-1 text-xs text-muted-foreground">Arithmetic</span>
            <div className="flex flex-wrap gap-1">
              {(catalog.math_ops as MathOp[]).map((op) => (
                <Button
                  key={op}
                  type="button"
                  variant="outline"
                  size="sm"
                  aria-label={`Arithmetic ${op}`}
                  className="h-7 min-w-8 font-mono"
                  onClick={() => {
                    setOpen(false)
                    onMath(op)
                  }}
                >
                  {op}
                </Button>
              ))}
              <Button
                type="button"
                variant="outline"
                size="sm"
                className="h-7 text-xs"
                onClick={() => {
                  setOpen(false)
                  onWrapBracket()
                }}
              >
                Bracket(…)
              </Button>
            </div>
          </div>
          {onCompare !== undefined && compareOps.length > 0 && (
            <div className="grid gap-0.5 border-t pt-1.5">
              <span className="px-1 text-xs text-muted-foreground">Comparison</span>
              {compareOps.map((op) => (
                <button
                  key={op}
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    onCompare(op)
                  }}
                  className="rounded-md px-2 py-1 text-left text-sm hover:bg-muted"
                >
                  {opLabel(op)}
                </button>
              ))}
            </div>
          )}
          {onCompare !== undefined && crossOps.length > 0 && (
            <div className="grid gap-0.5 border-t pt-1.5">
              <span className="px-1 text-xs text-muted-foreground">Cross</span>
              {crossOps.map((op) => (
                <button
                  key={op}
                  type="button"
                  onClick={() => {
                    setOpen(false)
                    onCompare(op)
                  }}
                  className="rounded-md px-2 py-1 text-left text-sm hover:bg-muted"
                >
                  {opLabel(op)}
                </button>
              ))}
            </div>
          )}
        </div>
      </PopoverContent>
    </Popover>
  )
}

export interface MathEditorProps {
  catalog: CatalogResponse
  node: MathNode
  side: string
  onChange: (next: Node) => void
  /** Renders either child operand recursively with full editing controls. */
  renderOperand: (child: Node, side: string, onChangeChild: (next: Node) => void) => ReactNode
}

/** Interactive `Bracket( left op right )` editor supporting arbitrary nested math expressions. */
export function MathEditor({ catalog, node, side, onChange, renderOperand }: MathEditorProps) {
  return (
    <span
      data-testid="bracket-expr"
      className="inline-flex max-w-full flex-wrap items-center gap-x-0.5 rounded-md border border-dashed border-border/80 bg-muted/25 px-1 py-0.5"
    >
      <WordButton
        aria-label={`Unwrap ${side} bracket`}
        title="Click to unwrap (keeps left side)"
        onClick={() => {
          onChange(node.left)
        }}
        className="px-0.5 font-semibold text-primary no-underline hover:underline"
      >
        Bracket(
      </WordButton>
      {renderOperand(node.left, `${side} left`, (left) => {
        onChange({ ...node, left })
      })}
      <OperationMenu
        catalog={catalog}
        label={`${side} left`}
        onMath={(op) => {
          onChange({
            ...node,
            left: { type: 'math', op, left: node.left, right: { type: 'number', value: 1 } },
          })
        }}
        onWrapBracket={() => {
          onChange({
            ...node,
            left: { type: 'math', op: '+', left: node.left, right: { type: 'number', value: 0 } },
          })
        }}
        onRemoveRight={() => {
          onChange(node.left)
        }}
      />
      <WordMenu
        label={`${side} math operator`}
        value={node.op}
        text={node.op}
        options={catalog.math_ops.map((o) => ({ value: o, label: o }))}
        onSelect={(op) => {
          onChange({ ...node, op: op as MathOp })
        }}
      />
      {renderOperand(node.right, `${side} right`, (right) => {
        onChange({ ...node, right })
      })}
      <span aria-hidden="true" className="px-0.5 text-sm font-semibold text-primary">
        )
      </span>
    </span>
  )
}

export interface FuncEditorProps {
  catalog: CatalogResponse
  node: FuncNode
  side: string
  onChange: (next: Node) => void
  renderOperand: (child: Node, side: string, onChangeChild: (next: Node) => void) => ReactNode
}

/** Interactive math function editor: `Abs( ... )`, `Sqrt( ... )`, etc. */
export function FuncEditor({ catalog, node, side, onChange, renderOperand }: FuncEditorProps) {
  return (
    <span className="inline-flex max-w-full flex-wrap items-center">
      <WordMenu
        label={`${side} function`}
        value={node.name}
        text={wordLabel(node.name)}
        options={catalog.functions.map((f) => ({ value: f, label: wordLabel(f) }))}
        onSelect={(name) => {
          onChange({ ...node, name: name as FunctionName })
        }}
      />
      <span aria-hidden="true" className="text-sm">
        (
      </span>
      {renderOperand(node.arg, `${side} argument`, (arg) => {
        onChange({ ...node, arg })
      })}
      <span aria-hidden="true" className="text-sm">
        )
      </span>
    </span>
  )
}
