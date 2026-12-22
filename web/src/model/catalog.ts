// Reads the engine's catalog (GET /api/catalog): labels, defaults and the "+" choices.
// No indicator, field or operator name is typed here: everything comes from the catalog.
import type { CatalogResponse } from '@/api/types'
import type {
  CompareNode,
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

/** Names whose plain capitalised form reads wrong. */
const NAME_LABELS: Record<string, string> = {
  rs_rating: 'RS Rating',
  percent_change: '%Change',
}

/** Display name of an indicator (e.g. percent_change -> %Change, upper-case otherwise). */
export function indicatorLabel(name: string): string {
  return NAME_LABELS[name] ?? name.toUpperCase()
}

/** "market_cap" -> "Market cap"; "rs_rating" -> "RS Rating". */
export function wordLabel(name: string): string {
  const fixed = NAME_LABELS[name]
  if (fixed !== undefined) return fixed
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

/** The day word of a rule operand: "Daily" for today (0 or missing), else "10 day ago" (always singular, the owner's wording). */
export function daysAgoText(days: number | undefined): string {
  return days === undefined || days === 0 ? 'Daily' : `${String(days)} day ago`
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

/**
 * The price an indicator reads when its node has no `source`: the default of the catalog's own
 * `source` parameter (of that indicator, else of the first indicator that has one). '' when the
 * catalog says nothing; this never throws, so a half-loaded catalog still renders.
 */
export function defaultSourceName(catalog: Catalog, indicatorName?: string): string {
  const own = indicatorName === undefined ? undefined : indicatorInfo(indicatorName, catalog)
  for (const info of own === undefined ? catalog.indicators : [own, ...catalog.indicators]) {
    const p = info.parameters.find((q) => q.name === SOURCE_PARAM)
    if (typeof p?.default === 'string') return p.default
  }
  return ''
}

/** A short readable label for a number part: "Close 1 day ago", "SMA(Close, 50)", "NIFTY 500 Close". */
export function describeOperand(node: Node, catalog: Catalog): string {
  switch (node.type) {
    case 'number':
      return String(node.value)
    case 'field':
      return `${wordLabel(node.name)}${ago(node.days_ago)}`
    case 'index':
      return (
        `${node.index} ${wordLabel(node.name ?? catalog.index_fields[0] ?? '')}`.trim() +
        ago(node.days_ago)
      )
    case 'indicator': {
      const parts: string[] = []
      if (hasSource(node.name, catalog))
        parts.push(
          node.source
            ? describeOperand(node.source, catalog)
            : wordLabel(defaultSourceName(catalog, node.name)),
        )
      for (const p of editableParams(node.name, catalog)) {
        const value: unknown = node.params?.[p.name] ?? p.default
        if (typeof value === 'number' || typeof value === 'string') parts.push(String(value))
      }
      return `${indicatorLabel(node.name)}(${parts.join(', ')})${ago(node.days_ago)}`
    }
    case 'window':
      return `${wordLabel(node.stat)}(${String(node.length)}, ${describeOperand(node.source, catalog)})${ago(node.days_ago)}`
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
  // a node must be built here, so a catalog with no price at all is an error
  const price = defaultSourceName(catalog) || catalog.fields[0]
  const source = (): Node => {
    if (price === undefined) throw new Error('the catalog lists no fields')
    return { type: 'field', name: price as FieldName }
  }
  const out: OperandChoice[] = [
    { section: 'Build', label: 'Number', make: () => ({ type: 'number', value: 0 }) },
  ]
  for (const name of catalog.fields) {
    if (name === 'rs_rating') continue // listed under Indicators below
    out.push({
      section: 'Price',
      label: wordLabel(name),
      make: () => ({ type: 'field', name: name as FieldName }),
    })
  }
  const fallbackField = defaultSourceName(catalog) || catalog.index_fields[0] || ''
  const defaultIndexField = (
    catalog.index_fields.includes(fallbackField)
      ? fallbackField
      : (catalog.index_fields[0] ?? fallbackField)
  ) as IndexFieldName
  for (const index of catalog.indexes)
    out.push({
      section: 'Index',
      label: index,
      make: () => ({ type: 'index', index, name: defaultIndexField }),
    })
  for (const ind of catalog.indicators) {
    const short = indicatorLabel(ind.name)
    const label =
      ind.name === 'percent_change'
        ? short
        : ind.summary
          ? `${short}: ${ind.summary}`
          : short
    out.push({
      section: 'Indicators',
      label,
      make: () => defaultIndicator(ind.name, catalog),
    })
  }
  if (catalog.fields.includes('rs_rating')) {
    out.push({
      section: 'Indicators',
      label: 'RS Rating: Relative Strength Rating',
      make: () => ({ type: 'field', name: 'rs_rating' }),
    })
  }
  for (const stat of catalog.window_stats)
    out.push({
      section: 'Math',
      label: wordLabel(stat),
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

/**
 * Changes an indicator's name and keeps what still fits: parameters with the same name, the same
 * kind of value (and, for a choice, a value the new indicator offers), the source when the new
 * indicator reads one, and days_ago. Everything else takes the catalog default.
 */
export function renameIndicator(
  node: IndicatorNode,
  name: string,
  catalog: Catalog,
): IndicatorNode {
  const fresh = defaultIndicator(name, catalog)
  const params: Record<string, number | string> = { ...fresh.params }
  for (const p of editableParams(name, catalog)) {
    const old: unknown = node.params?.[p.name]
    if (typeof old !== 'number' && typeof old !== 'string') continue
    if (typeof old !== typeof params[p.name]) continue
    const choices = paramChoices(name, p, catalog)
    if (choices !== null && !choices.includes(String(old))) continue
    params[p.name] = old
  }
  const next: IndicatorNode = { ...fresh, params }
  if (node.source !== undefined && hasSource(name, catalog)) next.source = node.source
  return node.days_ago === undefined ? next : { ...next, days_ago: node.days_ago }
}

/** A new rule to start from: "<default price> > 0" (the first catalog operator). */
export function starterRule(catalog: Catalog): CompareNode {
  // a node must be built here, so a catalog with no fields is an error
  const price = defaultSourceName(catalog) || catalog.fields[0]
  if (price === undefined) throw new Error('the catalog lists no fields')
  return {
    type: 'compare',
    op: (catalog.compare_ops[0] ?? '>') as CompareOp,
    left: { type: 'field', name: price as FieldName },
    right: { type: 'number', value: 0 },
  }
}
