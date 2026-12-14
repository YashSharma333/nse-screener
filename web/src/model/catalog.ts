// Reads the engine's catalog (GET /api/catalog): labels, defaults and the "+" choices.
// No indicator, field or operator name is typed here: everything comes from the catalog.
import type { CatalogResponse } from '@/api/types'
import type {
  CompareOp,
  FieldName,
  FunctionName,
  IndexFieldName,
  IndicatorNode,
  MathOp,
  Node,
  WindowStat,
} from './tree'

type Catalog = CatalogResponse
type Param = Catalog['indicators'][number]['parameters'][number]

export type OperandSection = 'Build' | 'Price' | 'Index' | 'Indicators' | 'Math'
export interface OperandChoice {
  section: OperandSection
  label: string
  make: () => Node
}

/** "market_cap" -> "Market cap". */
export function wordLabel(name: string): string {
  const spaced = name.replaceAll('_', ' ')
  return spaced.charAt(0).toUpperCase() + spaced.slice(1)
}

const OP_WORDS: Record<string, string> = {
  '>': 'Greater than',
  '>=': 'Greater than or equal to',
  '<': 'Less than',
  '<=': 'Less than or equal to',
  '=': 'Equal to',
  '!=': 'Not equal to',
}

/** Plain name of a compare operator; a word-style one ("crossed_x") is made readable ("Crossed x"). */
export function opLabel(op: string): string {
  return OP_WORDS[op] ?? wordLabel(op)
}

/** "today", "1 day ago", "5 days ago". */
export function daysAgoText(days: number | undefined): string {
  return days === undefined || days === 0 ? 'today' : ago(days).trim()
}

/** The parameter name that holds the source part (it lives in the node's `source`, not in `params`). */
const SOURCE_PARAM = 'source'

export function indicatorInfo(name: string, catalog: Catalog) {
  return catalog.indicators.find((i) => i.name === name)
}

/** Parameters the user sets as numbers or choices (the source is a part, edited separately). */
export function editableParams(name: string, catalog: Catalog): Param[] {
  return (indicatorInfo(name, catalog)?.parameters ?? []).filter((p) => p.name !== SOURCE_PARAM)
}

/** True when the indicator reads a source part (price by default). */
export function hasSource(name: string, catalog: Catalog): boolean {
  return (indicatorInfo(name, catalog)?.parameters ?? []).some((p) => p.name === SOURCE_PARAM)
}

/** Allowed values of a text parameter: its own choices, or the indicator's outputs for `output`. */
export function paramChoices(name: string, param: Param, catalog: Catalog): string[] | null {
  if (param.choices != null && param.choices.length > 0) return param.choices
  const outputs = indicatorInfo(name, catalog)?.outputs ?? []
  return param.name === 'output' && outputs.length > 0 ? outputs : null
}

function ago(days: number | undefined): string {
  if (days === undefined || days === 0) return ''
  return ` ${String(days)} ${days === 1 ? 'day' : 'days'} ago`
}

/** The default source of an indicator, window or price pick: the first listed field that is a price. */
function defaultSourceField(catalog: Catalog): FieldName {
  const first = catalog.fields[0]
  if (first === undefined) throw new Error('the catalog lists no fields')
  return (catalog.fields.find((f) => f === 'close') ?? first) as FieldName
}

/** A short readable label for a number part: "Close 1 day ago", "SMA(Close, 50)", "NIFTY 500 Close". */
export function describeOperand(node: Node, catalog: Catalog): string {
  switch (node.type) {
    case 'number':
      return String(node.value)
    case 'field':
      return `${wordLabel(node.name)}${ago(node.days_ago)}`
    case 'index':
      return `${node.index} ${wordLabel(node.name ?? catalog.index_fields[0] ?? '')}${ago(node.days_ago)}`
    case 'indicator': {
      const parts: string[] = []
      if (hasSource(node.name, catalog))
        parts.push(
          node.source
            ? describeOperand(node.source, catalog)
            : wordLabel(defaultSourceField(catalog)),
        )
      for (const p of editableParams(node.name, catalog)) {
        const value: unknown = node.params?.[p.name] ?? p.default
        if (typeof value === 'number' || typeof value === 'string') parts.push(String(value))
      }
      return `${node.name.toUpperCase()}(${parts.join(', ')})${ago(node.days_ago)}`
    }
    case 'window':
      return `${wordLabel(node.stat)}(${describeOperand(node.source, catalog)}, ${String(node.length)} days)${ago(node.days_ago)}`
    case 'math':
      return `(${describeOperand(node.left, catalog)} ${node.op} ${describeOperand(node.right, catalog)})`
    case 'func':
      return `${wordLabel(node.name)}(${describeOperand(node.arg, catalog)})`
    case 'compare':
      return 'Rule'
    case 'group':
      return 'Group'
  }
}

/** An indicator with every parameter at its catalog default (the source is left out: price). */
export function defaultIndicator(name: string, catalog: Catalog): IndicatorNode {
  if (indicatorInfo(name, catalog) === undefined) throw new Error(`unknown indicator "${name}"`)
  const params: Record<string, number | string> = {}
  for (const p of editableParams(name, catalog)) {
    if (typeof p.default === 'number' || typeof p.default === 'string') params[p.name] = p.default
  }
  return { type: 'indicator', name, params }
}

/** Everything the "+" picker and the operand menus may offer, in the order of spec 7.3a. */
export function operandChoices(catalog: Catalog): OperandChoice[] {
  const source = (): Node => ({ type: 'field', name: defaultSourceField(catalog) })
  const out: OperandChoice[] = [
    { section: 'Build', label: 'Number', make: () => ({ type: 'number', value: 0 }) },
  ]
  for (const name of catalog.fields)
    out.push({
      section: 'Price',
      label: wordLabel(name),
      make: () => ({ type: 'field', name: name as FieldName }),
    })
  for (const index of catalog.indexes)
    for (const name of catalog.index_fields)
      out.push({
        section: 'Index',
        label: `${index} ${wordLabel(name)}`,
        make: () => ({ type: 'index', index, name: name as IndexFieldName }),
      })
  for (const ind of catalog.indicators)
    out.push({
      section: 'Indicators',
      label: ind.summary ? `${ind.name.toUpperCase()}: ${ind.summary}` : ind.name.toUpperCase(),
      make: () => defaultIndicator(ind.name, catalog),
    })
  for (const stat of catalog.window_stats)
    out.push({
      section: 'Math',
      label: `${wordLabel(stat)} over n days`,
      make: () => ({
        type: 'window',
        stat: stat as WindowStat,
        length: 20,
        // "count" counts the days a true/false part holds, so its source is a rule
        source:
          stat === 'count'
            ? {
                type: 'compare',
                op: (catalog.compare_ops[0] ?? '>') as CompareOp,
                left: source(),
                right: { type: 'number', value: 0 },
              }
            : source(),
      }),
    })
  for (const name of catalog.functions)
    out.push({
      section: 'Math',
      label: wordLabel(name),
      make: () => ({ type: 'func', name: name as FunctionName, arg: source() }),
    })
  for (const op of catalog.math_ops)
    out.push({
      section: 'Math',
      label: `a ${op} b`,
      make: () => ({
        type: 'math',
        op: op as MathOp,
        left: source(),
        right: { type: 'number', value: 1 },
      }),
    })
  return out
}

/** Copy of a node with days_ago set; 0 removes the key so an untouched node dumps like the backend's. */
export function setDaysAgo<N extends { days_ago?: number }>(node: N, days: number): N {
  const copy = { ...node }
  if (days === 0) delete copy.days_ago
  else copy.days_ago = days
  return copy
}
