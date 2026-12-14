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
import { MODE_LABELS } from '@/model/groupModes'
import {
  isTrueFalse,
  MAX_TEXT,
  parseTree,
  type CompareOp,
  type GroupMode,
  type GroupNode,
  type Node,
} from '@/model/tree'

/** A scan from the library or My scans that can be inserted as a group. */
export interface SavedChoice {
  id: string
  name: string
  source: 'Library' | 'My scans'
  /** Untrusted until parseTree has read it. */
  condition: unknown
}

export interface AddMenuProps {
  groupPath: string
  /** The group's name for the button's accessible name: "Add to Group 1". */
  title: string
  catalog: CatalogResponse
  saved: readonly SavedChoice[]
  onAdd: (node: Node) => void
}

interface AddEntry extends PickerEntry {
  make: () => Node | null
}

const SECTIONS = ['Build', 'Price', 'Index', 'Indicators', 'Math'] as const

function clip(text: string): string {
  // by code points, so an emoji is never cut in half
  return Array.from(text).slice(0, MAX_TEXT).join('')
}

/** Everything the picker offers; only true/false parts can live in a group, so a number-kind pick becomes "<pick> > 0". */
function buildEntries(catalog: CatalogResponse, saved: readonly SavedChoice[]): AddEntry[] {
  const entries: AddEntry[] = [
    {
      id: 'build-rule',
      section: 'Build',
      label: 'New rule: Price > 0 (a starting point)',
      make: () => starterRule(catalog),
    },
  ]
  for (const mode of catalog.group_modes as GroupMode[]) {
    // a mode this app has no words for is left out rather than shown as "undefined"
    if (!Object.hasOwn(MODE_LABELS, mode)) continue
    entries.push({
      id: `build-group-${mode}`,
      section: 'Build',
      label: `Sub-group: ${MODE_LABELS[mode]}`,
      make: () => {
        // the engine refuses "at least 2" with fewer than two children: start with two rules
        const need = mode === 'any_2' ? 2 : 1
        const group: GroupNode = {
          type: 'group',
          mode,
          children: Array.from({ length: need }, () => starterRule(catalog)),
        }
        return group
      },
    })
  }
  for (const scan of saved) {
    // never run here: only copied into the tree as a group, after the same shape check as an import
    const parsed = parseTree(scan.condition)
    if (!parsed.ok || !isTrueFalse(parsed.tree)) continue
    entries.push({
      id: `saved-${scan.source}-${scan.id}`,
      section: 'Build',
      label: `Saved scan: ${scan.name} (${scan.source})`,
      make: () => {
        const copy = parseTree(scan.condition)
        if (!copy.ok || !isTrueFalse(copy.tree)) return null
        const label = clip(scan.name)
        if (copy.tree.type === 'group') return { ...copy.tree, label }
        return { type: 'group', mode: 'all', label, children: [copy.tree] }
      },
    })
  }
  const op = (catalog.compare_ops[0] ?? '>') as CompareOp
  operandChoices(catalog).forEach((choice, i) => {
    if (choice.section === 'Build') return // "Number" alone is not a rule; "New rule" above is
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
  saved: readonly SavedChoice[]
  onPick: (node: Node) => void
}

/** The search and its choices; mounted only while the dialog is open, so a closed menu costs nothing. */
function AddPicker({ catalog, saved, onPick }: PickerProps) {
  const entries = useMemo(() => buildEntries(catalog, saved), [catalog, saved])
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

/** The "+" button at the end of a group: a searchable dialog that adds a rule, a sub-group or a saved scan. */
export function AddMenu({ groupPath, title, catalog, saved, onAdd }: AddMenuProps) {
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
          // the search box gets focus, not the close button
          e.preventDefault()
          const box = (e.currentTarget as HTMLElement | null)?.querySelector<HTMLElement>(
            '[role="combobox"]',
          )
          box?.focus()
        }}
      >
        <DialogHeader>
          <DialogTitle>Add to {title}</DialogTitle>
          <DialogDescription>Pick a rule, a sub-group or a saved scan.</DialogDescription>
        </DialogHeader>
        <AddPicker
          catalog={catalog}
          saved={saved}
          onPick={(node) => {
            setOpen(false)
            onAdd(node)
          }}
        />
      </DialogContent>
    </Dialog>
  )
}
