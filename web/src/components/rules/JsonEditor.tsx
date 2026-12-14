import { useMemo, useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogHeader,
  DialogTitle,
  DialogTrigger,
} from '@/components/ui/dialog'
import { isTrueFalse, parseTree, type Node } from '@/model/tree'

export interface JsonEditorProps {
  tree: Node
  /** Called only with a tree that passed parseTree (strict, 300 parts at most). */
  onApply: (next: Node) => void
}

/** Longest text the editor will read (a 300-part tree is far smaller). */
const MAX_JSON_TEXT = 1_000_000
/** Longest part of a checker message shown (it can quote what was typed). */
const MAX_SHOWN = 200

/** Why the text cannot be applied, or the tree to apply. Text is only parsed, never run or inserted as HTML. */
function read(text: string): { ok: true; tree: Node } | { ok: false; message: string } {
  if (text.length > MAX_JSON_TEXT) return { ok: false, message: 'That text is too long.' }
  let json: unknown
  try {
    json = JSON.parse(text)
  } catch {
    return { ok: false, message: 'That is not valid JSON.' }
  }
  const parsed = parseTree(json)
  if (!parsed.ok) {
    const message =
      parsed.message.length > MAX_SHOWN ? `${parsed.message.slice(0, MAX_SHOWN)}…` : parsed.message
    return { ok: false, message }
  }
  if (!isTrueFalse(parsed.tree)) {
    return { ok: false, message: 'The top part must be a rule or a group.' }
  }
  return { ok: true, tree: parsed.tree }
}

/** "Edit as JSON": the whole scan as text, applied only when it is a valid tree. */
export function JsonEditor({ tree, onApply }: JsonEditorProps) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState('')
  const [opened, setOpened] = useState('')
  const [error, setError] = useState<string | null>(null)
  // Only built while the dialog is open: a closed editor costs nothing on each page render.
  const current = useMemo(() => (open ? JSON.stringify(tree, null, 2) : ''), [open, tree])
  // The text is only set when the dialog opens: a change elsewhere never overwrites what is typed.
  const changedElsewhere = open && current !== opened

  function change(next: boolean) {
    if (next) {
      const now = JSON.stringify(tree, null, 2)
      setText(now)
      setOpened(now)
      setError(null)
    }
    setOpen(next)
  }

  function apply() {
    const result = read(text)
    if (!result.ok) {
      setError(result.message)
      return
    }
    setOpen(false)
    if (JSON.stringify(result.tree) !== JSON.stringify(tree)) onApply(result.tree)
  }

  return (
    <Dialog open={open} onOpenChange={change}>
      <DialogTrigger asChild>
        <Button type="button" variant="outline" size="sm">
          Edit as JSON
        </Button>
      </DialogTrigger>
      <DialogContent className="sm:max-w-2xl">
        <DialogHeader>
          <DialogTitle>Edit as JSON</DialogTitle>
          <DialogDescription>
            The scan as text, for advanced use. It is applied only if it is a valid scan.
          </DialogDescription>
        </DialogHeader>
        <textarea
          aria-label="Scan as JSON"
          aria-invalid={error !== null}
          spellCheck={false}
          rows={16}
          value={text}
          className="w-full rounded-md border bg-background p-2 font-mono text-xs"
          onChange={(e) => {
            setText(e.target.value)
            setError(null)
          }}
        />
        {changedElsewhere && (
          <p role="status" className="text-sm text-muted-foreground">
            The scan changed while this was open. Applying replaces it with the text above.
          </p>
        )}
        {error !== null && (
          <p role="alert" className="text-sm text-destructive">
            {error}
          </p>
        )}
        <div className="flex gap-2">
          <Button type="button" onClick={apply}>
            Apply
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              change(false)
            }}
          >
            Cancel
          </Button>
        </div>
      </DialogContent>
    </Dialog>
  )
}
