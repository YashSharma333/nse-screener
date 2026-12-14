import { NumberEditor } from './NumberEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import {
  daysAgoText,
  defaultIndicator,
  editableParams,
  hasSource,
  paramChoices,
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
  const source = node.source?.type === 'field' ? node.source.name : (catalog.fields[0] ?? '')
  return (
    <>
      <WordMenu
        label={`${side} indicator`}
        value={node.name}
        text={label}
        options={catalog.indicators.map((i) => ({ value: i.name, label: i.name.toUpperCase() }))}
        onSelect={(name) => {
          const fresh = defaultIndicator(name, catalog)
          onChange(node.days_ago === undefined ? fresh : { ...fresh, days_ago: node.days_ago })
        }}
      />
      {hasSource(node.name, catalog) && (
        <WordMenu
          label={`${side} ${label} source`}
          value={source}
          text={wordLabel(source)}
          options={catalog.fields.map((f) => ({ value: f, label: wordLabel(f) }))}
          onSelect={(name) => {
            onChange({ ...node, source: { type: 'field', name: name as FieldName } })
          }}
        />
      )}
      {editableParams(node.name, catalog).map((p) => {
        const raw = node.params?.[p.name] ?? p.default
        const choices = paramChoices(node.name, p, catalog)
        if (choices !== null) {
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
        if (typeof raw !== 'number') return null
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
