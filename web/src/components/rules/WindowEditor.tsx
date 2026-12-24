import type { ReactNode } from 'react'
import { DayEditor } from './DayEditor'
import { NumberEditor } from './NumberEditor'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import { starterRule, wordLabel } from '@/model/catalog'
import type { Node, WindowNode, WindowStat } from '@/model/tree'

export interface WindowEditorProps {
  catalog: CatalogResponse
  node: WindowNode
  side: string
  onChange: (next: WindowNode) => void
  /** Renders the inner numeric operand recursively so any OHLCV, indicator, index, or math works. */
  renderSource: (source: Node, side: string, onChangeSource: (next: Node) => void) => ReactNode
  /** Opens the cross-category operand picker directly from the window stat menu. */
  onSwitchType?: () => void
}

/**
 * Editable WindowNode editor: `1 day ago Max(252, Daily Close)`.
 * Day offset, stat, period length, and inner operand are all interactive directly.
 */
export function WindowEditor({
  catalog,
  node,
  side,
  onChange,
  renderSource,
  onSwitchType,
}: WindowEditorProps) {
  function changeStat(nextStat: string) {
    const stat = nextStat as WindowStat
    if (stat === node.stat) return
    if (stat === 'count') {
      const source =
        node.source.type === 'compare' || node.source.type === 'group'
          ? node.source
          : starterRule(catalog)
      onChange({ ...node, stat, source })
      return
    }
    const source =
      node.source.type === 'compare' || node.source.type === 'group'
        ? starterRule(catalog).left
        : node.source
    onChange({ ...node, stat, source })
  }

  return (
    <span
      data-testid="window-call"
      className="inline-flex max-w-full flex-wrap items-center whitespace-nowrap"
    >
      <span className="inline-flex items-center whitespace-nowrap">
        <DayEditor node={node} side={side} onChange={onChange} />{' '}
        <WordMenu
          label={`${side} window stat`}
          value={node.stat}
          text={wordLabel(node.stat)}
          options={catalog.window_stats.map((s) => ({ value: s, label: wordLabel(s) }))}
          onSelect={changeStat}
          onSwitchType={onSwitchType}
        />
        <span aria-hidden="true" className="-ml-0.5">
          (
        </span>
      </span>
      <NumberEditor
        value={node.length}
        label={`${side} window length`}
        integer
        min={1}
        onApply={(length) => {
          onChange({ ...node, length })
        }}
      />
      <span aria-hidden="true" className="-ml-0.5 pr-0.5">
        {', '}
      </span>
      {node.stat === 'count' ? (
        <span className="px-0.5 text-sm text-muted-foreground">rule</span>
      ) : (
        <span className="inline-flex max-w-full flex-wrap items-center">
          {renderSource(node.source, `${side} source`, (source) => {
            onChange({ ...node, source })
          })}
        </span>
      )}
      <span aria-hidden="true" className="-ml-0.5">
        )
      </span>
    </span>
  )
}
