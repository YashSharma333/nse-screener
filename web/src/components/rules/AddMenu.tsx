import { Plus } from 'lucide-react'
import { useMemo, useState } from 'react'
import { PickerSearch, type PickerEntry } from './PickerSearch'
import type { CatalogResponse } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { operandChoices, starterRule } from '@/model/catalog'
import type { CompareOp, GroupNode, Node } from '@/model/tree'

/** Retained for prop compatibility; saved scans are no longer listed in the + picker (Phase 5B). */
export interface SavedChoice {
  id: string
  name: string
  source: 'Library' | 'My scans'
  condition: unknown
}

export interface AddMenuProps {
  groupPath: string
  /** The group's name for the button's accessible name: "Add to Group 1". */
  title: string
  catalog: CatalogResponse
  saved?: readonly SavedChoice[]
  onAdd: (node: Node) => void
}

interface AddEntry extends PickerEntry {
  make: () => Node | null
}

const SECTIONS = ['Build', 'Price', 'Index', 'Indicators', 'Math'] as const

/** Clean rule picker: single Sub-group entry, Price, Index (names only), Indicators, and Math. */
function buildEntries(catalog: CatalogResponse): AddEntry[] {
  const entries: AddEntry[] = [
    {
      id: 'build-subgroup',
      section: 'Build',
      label: 'Sub-group',
      make: (): GroupNode => ({
        type: 'group',
        mode: 'all',
        children: [starterRule(catalog)],
      }),
    },
  ]
  const op = (catalog.compare_ops[0] ?? '>') as CompareOp
  operandChoices(catalog).forEach((choice, i) => {
    if (choice.section === 'Build') return
    entries.push({
      id: `operand-${String(i)}`,
      section: choice.section,
      label: choice.label,
      make: () => ({
        type: 'compare',
        op,
        left: choice.make(),
        right: { type: 'number', value: 0 },
      }),
    })
  })
  return entries
}

interface PickerProps {
  catalog: CatalogResponse
  onPick: (node: Node) => void
}

function AddPicker({ catalog, onPick }: PickerProps) {
  const entries = useMemo(() => buildEntries(catalog), [catalog])
  const byId = useMemo(() => new Map(entries.map((e) => [e.id, e])), [entries])
  return (
    <PickerSearch
      entries={entries}
      sections={SECTIONS}
      onPick={(entry) => {
        const node = byId.get(entry.id)?.make()
        if (node === null || node === undefined) return
        onPick(node)
      }}
    />
  )
}

/** The "+" button at the end of a group: neutral "Add new rule" searchable dialog. */
export function AddMenu({ groupPath, title, catalog, onAdd }: AddMenuProps) {
  const [open, setOpen] = useState(false)

  return (
    <Dialog open={open} onOpenChange={setOpen}>
      <DialogTrigger asChild>
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-label={`Add to ${title}`}
          data-group-path={groupPath}
        >
          <Plus aria-hidden />
          Add
        </Button>
      </DialogTrigger>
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
          <DialogTitle>Add new rule</DialogTitle>
          <DialogDescription>Pick a field, index, indicator, math part, or sub-group.</DialogDescription>
        </DialogHeader>
        <AddPicker
          catalog={catalog}
          onPick={(node) => {
            setOpen(false)
            onAdd(node)
          }}
        />
      </DialogContent>
    </Dialog>
  )
}
