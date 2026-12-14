import { NumberEditor } from './NumberEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import {
  daysAgoText,
  defaultSourceName,
  describeOperand,
  editableParams,
  hasSource,
  paramChoices,
  renameIndicator,
  setDaysAgo,
  wordLabel,
} from '@/model/catalog'
import type { FieldName, IndicatorNode } from '@/model/tree'

export interface IndicatorParamsProps {
  catalog: CatalogResponse
  node: IndicatorNode
  onChange: (node: IndicatorNode) => void
  side: string
}

/** An indicator as words: its name (a menu), its source, its numbers and choices, and "n days ago". */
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
    <span key={name} className="px-1.5 text-sm">
      {name}: {typeof raw === 'string' || typeof raw === 'number' ? String(raw) : 'not set'}
    </span>
  )
  return (
    <>
      <WordMenu
        label={`${side} indicator`}
        value={node.name}
        text={label}
        options={catalog.indicators.map((i) => ({ value: i.name, label: i.name.toUpperCase() }))}
        onSelect={(name) => {
          onChange(renameIndicator(node, name, catalog))
        }}
      />
      {hasSource(node.name, catalog) && source === null && node.source !== undefined && (
        <span className="px-1.5 text-sm">{describeOperand(node.source, catalog)}</span>
      )}
      {hasSource(node.name, catalog) && source !== null && (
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
      )}
      {editableParams(node.name, catalog).map((p) => {
        const raw: unknown = node.params && p.name in node.params ? node.params[p.name] : p.default
        const choices = paramChoices(node.name, p, catalog)
        if (choices !== null) {
          if (typeof raw !== 'string' && raw !== undefined && raw !== null) return odd(p.name, raw)
          const current = typeof raw === 'string' ? raw : (choices[0] ?? '')
          return (
            <WordMenu
              key={p.name}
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
        if (typeof raw !== 'number') return odd(p.name, raw)
        return (
          <NumberEditor
            key={p.name}
            value={raw}
            label={`${side} ${label} ${p.name}`}
            integer={p.type.includes('int')}
            min={p.type.includes('int') ? 1 : undefined}
            onApply={(v) => {
              setParam(p.name, v)
            }}
          />
        )
      })}
      <NumberEditor
        value={node.days_ago ?? 0}
        label={`${side} days ago`}
        display={daysAgoText(node.days_ago)}
        integer
        min={0}
        onApply={(days) => {
          onChange(setDaysAgo(node, days))
        }}
      />
    </>
  )
}
