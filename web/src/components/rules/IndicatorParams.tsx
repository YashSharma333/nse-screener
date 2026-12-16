import type { ReactNode } from 'react'
import { DayEditor } from './DayEditor'
import { NumberEditor } from './NumberEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import {
  defaultSourceName,
  describeOperand,
  editableParams,
  hasSource,
  paramChoices,
  renameIndicator,
  wordLabel,
} from '@/model/catalog'
import type { FieldName, IndicatorNode } from '@/model/tree'

export interface IndicatorParamsProps {
  catalog: CatalogResponse
  node: IndicatorNode
  onChange: (node: IndicatorNode) => void
  side: string
}

/** An indicator as words: its name (a menu), its source, its numbers and choices, written like a call: "Daily SMA(Close, 50)". */
export function IndicatorParams({ catalog, node, onChange, side }: IndicatorParamsProps) {
  const label = node.name.toUpperCase()
  const setParam = (name: string, value: number | string) => {
    onChange({ ...node, params: { ...node.params, [name]: value } })
  }
  // no source on the node means the engine default, which the catalog states
  const source =
    node.source === undefined
      ? defaultSourceName(catalog, node.name)
      : node.source.type === 'field'
        ? node.source.name
        : null
  // a value the editors cannot take (null, text where a number belongs) stays visible, read-only
  const odd = (name: string, raw: unknown) => (
    <span className="min-w-0 whitespace-normal break-words px-1.5 text-sm">
      {name}: {typeof raw === 'string' || typeof raw === 'number' ? String(raw) : 'not set'}
    </span>
  )
  // everything inside the brackets, in order; brackets and commas are plain text, not buttons
  const inside: { key: string; el: ReactNode }[] = []
  if (hasSource(node.name, catalog) && source === null && node.source !== undefined) {
    inside.push({
      key: 'source',
      el: (
        <span className="min-w-0 whitespace-normal break-words px-1.5 text-sm">
          {describeOperand(node.source, catalog)}
        </span>
      ),
    })
  }
  if (hasSource(node.name, catalog) && source !== null) {
    inside.push({
      key: 'source',
      el: (
        <WordMenu
          label={`${side} ${label} source`}
          value={source}
          text={wordLabel(source)}
          options={catalog.fields.map((f) => ({ value: f, label: wordLabel(f) }))}
          onSelect={(name) => {
            // keep days_ago when the source is already a price
            const keep = node.source?.type === 'field' ? node.source : { type: 'field' as const }
            onChange({ ...node, source: { ...keep, name: name as FieldName } })
          }}
        />
      ),
    })
  }
  for (const p of editableParams(node.name, catalog)) {
    const raw: unknown = node.params && p.name in node.params ? node.params[p.name] : p.default
    const choices = paramChoices(node.name, p, catalog)
    let el: ReactNode
    if (choices !== null) {
      if (typeof raw !== 'string' && raw !== undefined && raw !== null) {
        el = odd(p.name, raw)
      } else {
        const current = typeof raw === 'string' ? raw : (choices[0] ?? '')
        el = (
          <WordMenu
            label={`${side} ${label} ${p.name}`}
            value={current}
            text={wordLabel(current)}
            options={choices.map((c) => ({ value: c, label: wordLabel(c) }))}
            onSelect={(v) => {
              setParam(p.name, v)
            }}
          />
        )
      }
    } else if (typeof raw !== 'number') {
      el = odd(p.name, raw)
    } else {
      el = (
        <NumberEditor
          value={raw}
          label={`${side} ${label} ${p.name}`}
          integer={p.type.includes('int')}
          min={p.type.includes('int') ? 1 : undefined}
          onApply={(v) => {
            setParam(p.name, v)
          }}
        />
      )
    }
    inside.push({ key: p.name, el })
  }
  return (
    <>
      {/* the call wraps only between units: [NAME(] [item,] [item,] [item)]; each unit never breaks inside itself */}
      <span
        data-testid="indicator-call"
        className="inline-flex max-w-full flex-wrap items-center gap-x-0.5"
      >
        <span data-testid="call-unit" className="inline-flex items-center whitespace-nowrap">
          {/* the day word is part of the first unit, so it can never sit alone on a line */}
          <DayEditor node={node} side={side} onChange={onChange} />{' '}
          <WordMenu
            label={`${side} indicator`}
            value={node.name}
            text={label}
            options={catalog.indicators.map((i) => ({
              value: i.name,
              label: i.name.toUpperCase(),
            }))}
            onSelect={(name) => {
              onChange(renameIndicator(node, name, catalog))
            }}
          />
          {inside.length > 0 && <span>(</span>}
        </span>
        {inside.map((item, i) => (
          <span
            key={item.key}
            data-testid="call-unit"
            className="inline-flex items-center whitespace-nowrap"
          >
            {item.el}
            {i < inside.length - 1 ? <span className="mr-1">, </span> : <span>)</span>}
          </span>
        ))}
      </span>
    </>
  )
}
