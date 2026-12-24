import { WordButton } from './WordButton'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuSeparator,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

export interface WordMenuProps {
  /** What the word is: "Operator", "Field". The button's name is "<label>: <current text>". */
  label: string
  value: string
  /** Text of the current value. */
  text: string
  options: ReadonlyArray<{ value: string; label: string }>
  onSelect: (value: string) => void
  /** Optional action to open the cross-category operand picker (Number, Price, Index, Indicators, Math). */
  onSwitchType?: () => void
  /** Optional destructive action (e.g. "Delete on Right" inside math operator menu). */
  dangerAction?: { label: string; onSelect: () => void }
}

/** A word of a rule that opens a short menu of choices (the chosen one carries a check mark). */
export function WordMenu({
  label,
  value,
  text,
  options,
  onSelect,
  onSwitchType,
  dangerAction,
}: WordMenuProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <WordButton aria-label={`${label}: ${text}`}>{text}</WordButton>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label={label}>
        <DropdownMenuRadioGroup value={value} onValueChange={onSelect}>
          {options.map((o) => (
            <DropdownMenuRadioItem key={o.value} value={o.value}>
              {o.label}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
        {onSwitchType !== undefined && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              onSelect={() => {
                onSwitchType()
              }}
            >
              Switch to another type…
            </DropdownMenuItem>
          </>
        )}
        {dangerAction !== undefined && (
          <>
            <DropdownMenuSeparator />
            <DropdownMenuItem
              className="text-destructive focus:text-destructive"
              onSelect={() => {
                dangerAction.onSelect()
              }}
            >
              {dangerAction.label}
            </DropdownMenuItem>
          </>
        )}
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
