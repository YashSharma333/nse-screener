import { MessageSquare } from 'lucide-react'
import { useId, useState } from 'react'
import { Button } from '@/components/ui/button'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import { MAX_TEXT } from '@/model/tree'

export interface NoteEditorProps {
  /** Name of the rule or group, for the button names: "Rule 1.0". */
  name: string
  note: string | undefined
  /** An empty text removes the note. */
  onSave: (note: string) => void
}

/** The 💬 button: opens a small box for a note of at most 200 characters, with a counter. */
export function NoteEditor({ name, note, onSave }: NoteEditorProps) {
  const [open, setOpen] = useState(false)
  const [text, setText] = useState(note ?? '')
  const [error, setError] = useState<string | null>(null)
  const id = useId()

  function change(next: boolean) {
    if (next) {
      setText(note ?? '')
      setError(null)
    }
    setOpen(next)
  }

  function save() {
    if (text.length > MAX_TEXT) {
      setError(`A note can have at most ${String(MAX_TEXT)} characters.`)
      return
    }
    setOpen(false)
    if (text !== (note ?? '')) onSave(text)
  }

  return (
    <Popover open={open} onOpenChange={change}>
      <PopoverTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="max-sm:size-10"
          aria-label={`Note for ${name}`}
          title={note === undefined ? `Add a note to ${name}` : `Edit the note of ${name}`}
        >
          <MessageSquare aria-hidden />
        </Button>
      </PopoverTrigger>
      <PopoverContent className="w-72">
        <div className="grid gap-2">
          <label htmlFor={`${id}-note`} className="text-xs text-muted-foreground">
            Note for {name}
          </label>
          <textarea
            id={`${id}-note`}
            rows={3}
            value={text}
            aria-invalid={error !== null}
            aria-describedby={`${id}-count`}
            className="w-full rounded-md border bg-background p-2 text-sm"
            onChange={(e) => {
              setText(e.target.value)
              setError(null)
            }}
          />
          <p
            id={`${id}-count`}
            className={
              text.length > MAX_TEXT ? 'text-sm text-destructive' : 'text-xs text-muted-foreground'
            }
          >
            {text.length} / {MAX_TEXT}
          </p>
          {error !== null && (
            <p role="alert" className="text-sm text-destructive">
              {error}
            </p>
          )}
          <div className="flex gap-2">
            <Button type="button" size="sm" aria-label="Save note" onClick={save}>
              Save
            </Button>
            <Button
              type="button"
              size="sm"
              variant="ghost"
              onClick={() => {
                change(false)
              }}
            >
              Cancel
            </Button>
          </div>
        </div>
      </PopoverContent>
    </Popover>
  )
}
