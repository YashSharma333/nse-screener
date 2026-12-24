import { useState, type ReactNode } from 'react'
import { DayEditor } from './DayEditor'
import { NumberEditor } from './NumberEditor'
import { PickerSearch, type PickerEntry } from './PickerSearch'
import { WordButton } from './WordButton'
import { WordMenu } from './WordMenu'
import type { CatalogResponse } from '@/api/types'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { operandChoices, starterRule, wordLabel } from '@/model/catalog'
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

const SECTIONS = ['Build', 'Price', 'Index', 'Indicators', 'Math'] as const

/** Editable picker to swap the inner operand of a WindowNode (e.g. Close -> WMA(Close, 10)). */
function InnerSourcePicker({
  catalog,
  side,
  onPick,
}: {
  catalog: CatalogResponse
  side: string
  onPick: (next: Node) => void
}) {
  const [open, setOpen] = useState(false)
  const choices = operandChoices(catalog)
  const entries: PickerEntry[] = choices.map((c, i) => ({
    id: `inner-${String(i)}`,
    section: c.section,
    label: c.label,
  }))
  const byId = new Map(entries.map((e, i) => [e.id, choices[i]]))

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <WordButton
          aria-label={`Change ${side} window source`}
          title="Change inner operand"
          className="px-0.5 text-xs text-muted-foreground no-underline hover:text-foreground"
        >
          ▾
        </WordButton>
      </DialogTrigger>
      <DialogContent className="sm:max-w-md">
        <DialogHeader>
          <DialogTitle>Choose operand</DialogTitle>
          <DialogDescription>Select a price, index, indicator, or math part.</DialogDescription>
        </DialogHeader>
        <PickerSearch
          entries={entries}
          sections={SECTIONS}
          onPick={(entry) => {
            const choice = byId.get(entry.id)
            if (choice === undefined) return
            setOpen(false)
            onPick(choice.make())
          }}
        />
      </DialogContent>
    </Dialog>
  )
}

/**
 * Fully editable WindowNode editor:
 * `1 day ago Max(252, Daily WMA(Close, 10))`.
 * Day offset, stat, period length, and inner operand are all interactive.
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
        <DayEditor node={node} side={side} onChange={onChange} />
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
          <InnerSourcePicker
            catalog={catalog}
            side={side}
            onPick={(source) => {
              onChange({ ...node, source })
            }}
          />
        </span>
      )}
      <span aria-hidden="true" className="-ml-0.5">
        )
      </span>
    </span>
  )
}
