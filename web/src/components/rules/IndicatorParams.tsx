import { useState, type ReactNode } from 'react'
import { DayEditor } from './DayEditor'
import { NumberEditor } from './NumberEditor'
import { OperandPicker } from './OperandPicker'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import {
  defaultSourceName,
  describeOperand,
  editableParams,
  hasSource,
  indicatorLabel,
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
  /** Optional custom renderer for a non-field source expression. */
  renderSource?: (node: IndicatorNode['source']) => ReactNode
  /** Opens the cross-category operand picker directly from the indicator menu. */
  onSwitchType?: () => void
}

/** An indicator call with snug spacing around parentheses and commas: "Daily SMA(Volume, 20)". */
export function IndicatorParams({
  catalog,
  node,
  onChange,
  side,
  renderSource,
  onSwitchType,
}: IndicatorParamsProps) {
  const [sourceSwitchOpen, setSourceSwitchOpen] = useState(false)
  const label = indicatorLabel(node.name)
  const setParam = (name: string, value: number | string) => {
    onChange({ ...node, params: { ...node.params, [name]: value } })
  }
  const source =
    node.source === undefined
      ? defaultSourceName(catalog, node.name)
      : node.source.type === 'field'
        ? node.source.name
        : null
  const odd = (name: string, raw: unknown) => (
    <span className="min-w-0 whitespace-normal break-words px-0.5 text-sm">
      {name}: {typeof raw === 'string' || typeof raw === 'number' ? String(raw) : 'not set'}
    </span>
  )
  const inside: { key: string; el: ReactNode }[] = []
  if (hasSource(node.name, catalog) && source === null && node.source !== undefined) {
    inside.push({
      key: 'source',
      el: renderSource ? (
        renderSource(node.source)
      ) : (
        <span className="min-w-0 whitespace-normal break-words px-0.5 text-sm">
          {describeOperand(node.source, catalog)}
        </span>
      ),
    })
  }
  if (hasSource(node.name, catalog) && source !== null) {
    inside.push({
      key: 'source',
      el: (
        <>
          <WordMenu
            label={`${side} ${label} source`}
            value={source}
            text={wordLabel(source)}
            options={catalog.fields.map((f) => ({ value: f, label: wordLabel(f) }))}
            onSelect={(name) => {
              const keep = node.source?.type === 'field' ? node.source : { type: 'field' as const }
              onChange({ ...node, source: { ...keep, name: name as FieldName } })
            }}
            onSwitchType={() => {
              setSourceSwitchOpen(true)
            }}
          />
          <OperandPicker
            catalog={catalog}
            side={`${side} ${label} source`}
            hideTrigger
            open={sourceSwitchOpen}
            onOpenChange={setSourceSwitchOpen}
            onPick={(next) => {
              onChange({ ...node, source: next })
            }}
          />
        </>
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
    <span data-testid="indicator-call" className="inline-flex max-w-full flex-wrap items-center">
      <span data-testid="call-unit" className="inline-flex items-center whitespace-nowrap">
        <DayEditor node={node} side={side} onChange={onChange} />{' '}
        <WordMenu
          label={`${side} indicator`}
          value={node.name}
          text={label}
          options={catalog.indicators.map((i) => ({
            value: i.name,
            label: indicatorLabel(i.name),
          }))}
          onSelect={(name) => {
            onChange(renameIndicator(node, name, catalog))
          }}
          onSwitchType={onSwitchType}
        />
        {inside.length > 0 && (
          <span aria-hidden="true" className="-ml-0.5">
            (
          </span>
        )}
      </span>
      {inside.map((item, i) => (
        <span
          key={item.key}
          data-testid="call-unit"
          className="inline-flex items-center whitespace-nowrap"
        >
          {item.el}
          {i < inside.length - 1 ? (
            <span aria-hidden="true" className="-ml-0.5 pr-0.5">
              {', '}
            </span>
          ) : (
            <span aria-hidden="true" className="-ml-0.5">
              )
            </span>
          )}
        </span>
      ))}
    </span>
  )
}
