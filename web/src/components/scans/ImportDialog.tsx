import { useState } from 'react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { useMessages } from '@/hooks/useMessages'
import { MAX_FILE, useMyScans } from '@/store/myScans'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/** Import a scan or a backup from a .json file or pasted text; a bad file changes nothing. */
export function ImportDialog({ open, onOpenChange }: Props) {
  const { importJson } = useMyScans()
  const messages = useMessages()
  const [text, setText] = useState('')
  const [file, setFile] = useState<File | null>(null)
  const [error, setError] = useState<string | null>(null)

  function close(next: boolean) {
    if (!next) {
      setText('')
      setFile(null)
      setError(null)
    }
    onOpenChange(next)
  }

  async function submit(e: React.SyntheticEvent) {
    e.preventDefault()
    let source = text
    if (file !== null) {
      if (file.size > MAX_FILE) {
        setError('That file is too large for a scan')
        return
      }
      try {
        source = await file.text()
      } catch {
        setError('That file could not be read')
        return
      }
    }
    if (source.length > MAX_FILE) {
      setError('That file is too large for a scan')
      return
    }
    if (source.trim() === '') {
      setError('Choose a file or paste the JSON text first')
      return
    }
    const result = importJson(source)
    if (!result.ok) {
      setError(result.message)
      return
    }
    messages.push(
      'success',
      result.count === 1
        ? `Imported "${result.scan.name}"`
        : `Imported ${String(result.count)} scans`,
    )
    close(false)
  }

  return (
    <Dialog open={open} onOpenChange={close}>
      <DialogContent>
        <form onSubmit={(e) => void submit(e)} className="grid gap-3">
          <DialogHeader>
            <DialogTitle>Import JSON</DialogTitle>
            <DialogDescription>
              Add a scan from a strategy file or a backup made here.
            </DialogDescription>
          </DialogHeader>
          <label className="grid gap-1 text-sm">
            Choose a JSON file
            <input
              type="file"
              accept=".json,application/json"
              onChange={(e) => {
                setFile(e.target.files?.[0] ?? null)
                setError(null)
              }}
            />
          </label>
          <label className="grid gap-1 text-sm">
            Or paste the JSON text
            <textarea
              className="min-h-24 rounded-md border bg-background p-2 font-mono text-xs"
              value={text}
              onChange={(e) => {
                setText(e.target.value)
                setError(null)
              }}
            />
          </label>
          <p className="text-xs text-muted-foreground">A chosen file replaces any pasted text.</p>
          {error !== null && (
            <p role="alert" className="text-sm text-red-700 dark:text-red-400">
              {error}
            </p>
          )}
          <DialogFooter>
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                close(false)
              }}
            >
              Cancel
            </Button>
            <Button type="submit">Import</Button>
          </DialogFooter>
        </form>
      </DialogContent>
    </Dialog>
  )
}
