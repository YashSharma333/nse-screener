import { ArrowLeftRight } from 'lucide-react'
import { useMemo, useState } from 'react'
import { PickerSearch, type PickerEntry } from './PickerSearch'
import { WordButton } from './WordButton'
import type { CatalogResponse } from '@/api/types'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { defaultSourceName, operandChoices } from '@/model/catalog'
import type { FieldName, Node } from '@/model/tree'

const SECTIONS = ['Number', 'Price', 'Index', 'Indicators', 'Math'] as const

interface OperandEntry extends PickerEntry {
  make: () => Node
}

function buildEntries(catalog: CatalogResponse): OperandEntry[] {
  const entries: OperandEntry[] = [
    {
      id: 'operand-number',
      section: 'Number',
      label: 'Number(0)',
      make: () => ({ type: 'number', value: 0 }),
    },
  ]
  const defaultField = defaultSourceName(catalog) || catalog.fields[0]
  if (defaultField !== undefined) {
    entries.push({
      id: 'operand-bracket',
      section: 'Math',
      label: 'Bracket ( … )',
      make: () => ({
        type: 'math',
        op: '+',
        left: { type: 'field', name: defaultField as FieldName },
        right: { type: 'number', value: 0 },
      }),
    })
  }
  operandChoices(catalog).forEach((choice, i) => {
    if (choice.section === 'Build') return
    entries.push({
      id: `operand-${String(i)}`,
      section: choice.section,
      label: choice.label,
      make: choice.make,
    })
  })
  return entries
}

export interface OperandPickerProps {
  catalog: CatalogResponse
  side: string
  /** Optional trigger text (e.g. "Number"). When omitted, renders a compact swap icon button. */
  triggerText?: string
  /** Hide the trigger button when opened strictly from a sibling WordMenu item. */
  hideTrigger?: boolean
  /** Optional controlled open state so sibling menus (e.g. FieldMenu/WindowEditor) can open this picker. */
  open?: boolean
  onOpenChange?: (open: boolean) => void
  onPick: (node: Node) => void
}

/** Searchable cross-category operand picker: switch freely between Number, Price, Index, Indicators, and Math. */
export function OperandPicker({
  catalog,
  side,
  triggerText,
  hideTrigger = false,
  open: controlledOpen,
  onOpenChange: controlledOnOpenChange,
  onPick,
}: OperandPickerProps) {
  const [internalOpen, setInternalOpen] = useState(false)
  const open = controlledOpen ?? internalOpen
  const setOpen = controlledOnOpenChange ?? setInternalOpen
  const entries = useMemo(() => buildEntries(catalog), [catalog])
  const byId = useMemo(() => new Map(entries.map((e) => [e.id, e])), [entries])

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      {!hideTrigger && (
        <DialogTrigger asChild>
          {triggerText !== undefined ? (
            <WordButton aria-label={`Change ${side} operand (switch to another type)`}>
              {triggerText}
            </WordButton>
          ) : (
            <button
              type="button"
              title={`Change ${side} operand (switch to another type)`}
              aria-label={`Change ${side} operand (switch to another type)`}
              className="inline-flex size-6 items-center justify-center rounded text-muted-foreground hover:bg-accent hover:text-foreground focus-visible:ring-3 focus-visible:ring-ring/50 focus-visible:outline-none max-sm:size-10"
            >
              <ArrowLeftRight className="h-3 w-3" aria-hidden="true" />
            </button>
          )}
        </DialogTrigger>
      )}
      <DialogContent
        className="sm:max-w-md"
        onOpenAutoFocus={(e) => {
          e.preventDefault()
          const box = (e.currentTarget as HTMLElement | null)?.querySelector<HTMLElement>(
            '[role="combobox"]',
          )
          box?.focus()
        }}
      >
        <DialogHeader>
          <DialogTitle>Choose operand</DialogTitle>
          <DialogDescription>
            Switch between Number, Price, Index, Indicators, or Math.
          </DialogDescription>
        </DialogHeader>
        <PickerSearch
          entries={entries}
          sections={SECTIONS}
          onPick={(entry) => {
            const next = byId.get(entry.id)?.make()
            if (next === undefined) return
            setOpen(false)
            onPick(next)
          }}
        />
      </DialogContent>
    </Dialog>
  )
}
