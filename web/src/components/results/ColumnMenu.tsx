import { useId } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'

export interface ColumnMenuProps {
  /** Every value column the scan can show. */
  all: string[]
  selected: string[]
  /** Most columns that may be shown (the API's `value_columns_max`). */
  max?: number
  onChange: (next: string[]) => void
}

export function ColumnMenu({ all, selected, max, onChange }: ColumnMenuProps) {
  const noteId = useId()
  const atMax = max !== undefined && selected.length >= max

  function toggle(column: string, checked: boolean) {
    // Keep the order of `all`, so the table columns do not jump around.
    const next = new Set(selected)
    if (checked) next.add(column)
    else next.delete(column)
    onChange(all.filter((c) => next.has(c)))
  }

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button type="button" variant="outline" size="sm">
          Columns
        </Button>
      </DialogTrigger>
      <DialogContent>
        <DialogHeader>
          <DialogTitle>Columns</DialogTitle>
          <DialogDescription>Choose the extra columns shown after Market cap.</DialogDescription>
        </DialogHeader>
        <ul className="grid max-h-80 grid-cols-2 gap-1 overflow-y-auto">
          {all.map((column) => {
            const checked = selected.includes(column)
            return (
              <li key={column}>
                <label className="flex items-center gap-2 rounded px-1 py-1 text-sm">
                  <input
                    type="checkbox"
                    checked={checked}
                    disabled={atMax && !checked}
                    aria-describedby={atMax ? noteId : undefined}
                    onChange={(e) => {
                      toggle(column, e.target.checked)
                    }}
                  />
                  {column}
                </label>
              </li>
            )
          })}
        </ul>
        {max !== undefined && (
          <p id={noteId} className="text-sm text-muted-foreground">
            {atMax
              ? `At most ${String(max)} columns can be shown.`
              : `${String(selected.length)} of ${String(max)} columns chosen.`}
          </p>
        )}
      </DialogContent>
    </Dialog>
  )
}
