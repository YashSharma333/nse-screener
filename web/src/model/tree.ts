// Condition tree types (mirror src/conditions/nodes.py), counting and shape checking.

/** At most this many parts (JSON objects) per tree: the API refuses more. */
export const MAX_PARTS = 300
/** At most this many characters in a note or a label. */
export const MAX_TEXT = 200

export const FIELD_NAMES = [
  'open',
  'high',
  'low',
  'close',
  'volume',
  'market_cap',
  'rs_rating',
] as const
export const INDEX_FIELD_NAMES = ['open', 'high', 'low', 'close'] as const
export const MATH_OPS = ['+', '-', '*', '/'] as const
export const FUNCTION_NAMES = [
  'abs',
  'sqrt',
  'log',
  'log10',
  'floor',
  'ceil',
  'round',
  'square',
] as const
export const COMPARE_OPS = [
  '>',
  '>=',
  '<',
  '<=',
  '=',
  '!=',
  'crossed_above',
  'crossed_below',
] as const
export const GROUP_MODES = ['all', 'any_1', 'any_2', 'any_3', 'any_4', 'any_5', 'any'] as const
export const WINDOW_STATS = ['max', 'min', 'sum', 'count', 'mean'] as const

export type FieldName = (typeof FIELD_NAMES)[number]
export type IndexFieldName = (typeof INDEX_FIELD_NAMES)[number]
export type MathOp = (typeof MATH_OPS)[number]
export type FunctionName = (typeof FUNCTION_NAMES)[number]
export type CompareOp = (typeof COMPARE_OPS)[number]
export type GroupMode = (typeof GROUP_MODES)[number]
export type WindowStat = (typeof WINDOW_STATS)[number]

export interface NumberNode {
  type: 'number'
  value: number
}
export interface FieldNode {
  type: 'field'
  name: FieldName
  days_ago?: number
}
export interface IndexNode {
  type: 'index'
  index: string
  name?: IndexFieldName
  days_ago?: number
}
export interface IndicatorNode {
  type: 'indicator'
  name: string
  params?: Record<string, number | string>
  source?: Node
  days_ago?: number
}
export interface WindowNode {
  type: 'window'
  stat: WindowStat
  length: number
  source: Node
  days_ago?: number
}
export interface MathNode {
  type: 'math'
  op: MathOp
  left: Node
  right: Node
}
export interface FuncNode {
  type: 'func'
  name: FunctionName
  arg: Node
}
export interface CompareNode {
  type: 'compare'
  op: CompareOp
  left: Node
  right: Node
  enabled?: boolean
  note?: string
}
export interface GroupNode {
  type: 'group'
  mode: GroupMode
  children: Node[]
  enabled?: boolean
  label?: string
  note?: string
  negate?: boolean
}

export type Node =
  | NumberNode
  | FieldNode
  | IndexNode
  | IndicatorNode
  | WindowNode
  | MathNode
  | FuncNode
  | CompareNode
  | GroupNode

/** True for compare and group: the parts that are true or false (and can be switched off). */
export function isTrueFalse(n: Node): n is CompareNode | GroupNode {
  return n.type === 'compare' || n.type === 'group'
}

/** Number of JSON objects in a tree (parts and params), the rule behind the 300-part limit; iterative. */
export function countParts(n: Node): number {
  let total = 0
  const pending: unknown[] = [n]
  while (pending.length > 0) {
    const item = pending.pop()
    if (Array.isArray(item)) pending.push(...(item as unknown[]))
    else if (item !== null && typeof item === 'object') {
      total += 1
      pending.push(...(Object.values(item) as unknown[]))
    }
  }
  return total
}

export type ParseResult = { ok: true; tree: Node } | { ok: false; message: string }

type Kind = 'number' | 'truefalse'
type Check = 'int0' | 'int1' | 'string' | 'bool' | 'text' | 'finite' | 'params'

interface Spec {
  kind: Kind
  /** Every allowed key in the backend's field order: [key, how to check, required]. */
  fields: Array<[string, Check | readonly string[], boolean]>
  /** Keys that hold a child part and the kind it must be. */
  parts: Array<[string, Kind, boolean]>
}

const DAYS: [string, Check, boolean] = ['days_ago', 'int0', false]
const SPECS: Record<string, Spec> = {
  number: { kind: 'number', fields: [['value', 'finite', true]], parts: [] },
  field: { kind: 'number', fields: [['name', FIELD_NAMES, true], DAYS], parts: [] },
  index: {
    kind: 'number',
    fields: [['index', 'string', true], ['name', INDEX_FIELD_NAMES, false], DAYS],
    parts: [],
  },
  indicator: {
    kind: 'number',
    fields: [['name', 'string', true], ['params', 'params', false], DAYS],
    parts: [['source', 'number', false]],
  },
  window: {
    kind: 'number',
    fields: [['stat', WINDOW_STATS, true], ['length', 'int1', true], DAYS],
    parts: [['source', 'number', true]],
  },
  math: {
    kind: 'number',
    fields: [['op', MATH_OPS, true]],
    parts: [
      ['left', 'number', true],
      ['right', 'number', true],
    ],
  },
  func: {
    kind: 'number',
    fields: [['name', FUNCTION_NAMES, true]],
    parts: [['arg', 'number', true]],
  },
  compare: {
    kind: 'truefalse',
    fields: [
      ['op', COMPARE_OPS, true],
      ['enabled', 'bool', false],
      ['note', 'text', false],
    ],
    parts: [
      ['left', 'number', true],
      ['right', 'number', true],
    ],
  },
  group: {
    kind: 'truefalse',
    fields: [
      ['mode', GROUP_MODES, true],
      ['enabled', 'bool', false],
      ['label', 'text', false],
      ['note', 'text', false],
      ['negate', 'bool', false],
    ],
    parts: [],
  },
}

function isObject(v: unknown): v is Record<string, unknown> {
  return typeof v === 'object' && v !== null && !Array.isArray(v)
}

const limitText = `this condition has more than ${String(MAX_PARTS)} parts; the limit is ${String(MAX_PARTS)}`

/** True when `key` is an optional field or an optional child part of this spec. */
function isOptional(spec: Spec, key: string): boolean {
  return (
    spec.fields.some((f) => f[0] === key && !f[2]) || spec.parts.some((p) => p[0] === key && !p[2])
  )
}

/** Joins a path and a step: "1" + "0" = "1.0"; the root has no prefix. */
function join(path: string, step: string): string {
  return path === '' ? step : `${path}.${step}`
}

/** Why a plain field value is wrong, or null when it is fine. */
function fieldProblem(check: Check | readonly string[], value: unknown): string | null {
  if (typeof check !== 'string') {
    return typeof value === 'string' && check.includes(value)
      ? null
      : `must be one of ${check.join(', ')}`
  }
  switch (check) {
    case 'int0':
      return Number.isInteger(value) && (value as number) >= 0
        ? null
        : 'must be a whole number, 0 or more'
    case 'int1':
      return Number.isInteger(value) && (value as number) >= 1
        ? null
        : 'must be a whole number, 1 or more'
    case 'finite':
      return typeof value === 'number' && Number.isFinite(value) ? null : 'must be a number'
    case 'string':
      return typeof value === 'string' && value.trim() !== '' ? null : 'must be a non-empty text'
    case 'bool':
      return typeof value === 'boolean' ? null : 'must be true or false'
    case 'text':
      if (typeof value !== 'string') return 'must be text'
      return value.length <= MAX_TEXT
        ? null
        : `is too long (${String(value.length)} characters; the limit is ${String(MAX_TEXT)})`
    case 'params':
      return isObject(value) &&
        Object.values(value).every(
          (v) => typeof v === 'string' || (typeof v === 'number' && Number.isFinite(v)),
        )
        ? null
        : 'must be an object of numbers and text'
  }
}

interface Work {
  src: unknown
  dst: Record<string, unknown> | null
  path: string
  /** Where the part sits, for messages: the path, or path.left for an operand. */
  place: string
  kind: Kind
  /** Called with the finished copy so the parent can hold it (keeps key order). */
  target: Record<string, unknown> | unknown[] | null
  key: string | number
}

/**
 * Checks the shape of a condition (known types, required fields, lengths, at most 300 parts) and
 * returns a copy with the same keys in the same order, or a plain message naming the place.
 * Iterative with an early stop, so a hostile deeply nested input cannot overflow the stack.
 */
export function parseTree(json: unknown): ParseResult {
  const fail = (place: string, text: string): ParseResult => ({
    ok: false,
    message: `At ${place === '' ? 'the root' : place}: ${text}`,
  })
  const holder: unknown[] = []
  const stack: Work[] = [
    { src: json, dst: null, path: '', place: '', kind: 'truefalse', target: holder, key: 0 },
  ]
  let count = 0
  let first = true
  while (stack.length > 0) {
    const item = stack.pop() as Work
    const { src, path, place } = item
    if (!isObject(src)) return fail(place, 'this is not a part (expected an object)')
    count += 1
    if (count > MAX_PARTS) return fail(place, limitText)
    const type = src.type
    const spec = typeof type === 'string' && Object.hasOwn(SPECS, type) ? SPECS[type] : undefined
    if (spec === undefined) return fail(place, `unknown part type ${JSON.stringify(type)}`)
    if (!first && spec.kind !== item.kind) {
      const want = item.kind === 'number' ? 'a number part' : 'a true/false part (compare or group)'
      return fail(place, `a ${String(type)} part cannot go here; this needs ${want}`)
    }
    first = false
    const typeName = String(type)
    const allowed = new Set([
      'type',
      ...spec.fields.map((f) => f[0]),
      ...spec.parts.map((p) => p[0]),
    ])
    if (type === 'group') allowed.add('children')
    for (const key of Object.keys(src)) {
      if (!allowed.has(key))
        return fail(place, `unknown field ${JSON.stringify(key)} on a ${typeName} part`)
    }
    for (const [key, check, required] of spec.fields) {
      if (!(key in src) || (src[key] === null && !required)) {
        if (required) return fail(place, `${typeName} is missing "${key}"`)
        continue
      }
      const problem = fieldProblem(check, src[key])
      if (problem !== null) return fail(place, `"${key}" ${problem}`)
      if (check === 'params') {
        // the params object is a part too: the API counts every JSON object
        count += 1
        if (count > MAX_PARTS) return fail(place, limitText)
      }
    }
    const copy: Record<string, unknown> = {}
    const children: Work[] = []
    for (const key of Object.keys(src)) {
      const partSpec = spec.parts.find((p) => p[0] === key)
      // null on an optional key means "not set" (saved strategy files can hold it): drop it
      if (src[key] === null && isOptional(spec, key)) continue
      if (partSpec !== undefined) {
        children.push({
          src: src[key],
          dst: null,
          path,
          place: join(place, key),
          kind: type === 'window' && src.stat === 'count' ? 'truefalse' : partSpec[1],
          target: copy,
          key,
        })
        copy[key] = undefined
      } else if (key === 'children') {
        const list = src.children
        if (!Array.isArray(list) || list.length === 0)
          return fail(place, '"children" must hold at least one part')
        const out: unknown[] = new Array<unknown>(list.length)
        copy[key] = out
        list.forEach((child: unknown, index: number) => {
          const childPath = join(path, String(index))
          children.push({
            src: child,
            dst: null,
            path: childPath,
            place: childPath,
            kind: 'truefalse',
            target: out,
            key: index,
          })
        })
      } else {
        copy[key] = key === 'params' ? structuredClone(src[key]) : src[key]
      }
    }
    for (const required of spec.parts) {
      if (required[2] && !(required[0] in src))
        return fail(place, `${typeName} is missing "${required[0]}"`)
    }
    if (type === 'group' && !('children' in src)) return fail(place, 'group is missing "children"')
    ;(item.target as Record<string | number, unknown>)[item.key] = copy
    // push in reverse so parts are checked in document order (first mistake reported first)
    for (let i = children.length - 1; i >= 0; i--) stack.push(children[i] as Work)
  }
  return { ok: true, tree: holder[0] as Node }
}
