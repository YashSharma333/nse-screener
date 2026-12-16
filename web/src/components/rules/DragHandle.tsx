import { GripVertical } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuItem,
  DropdownMenuTrigger,
} from '@/components/ui/dropdown-menu'

export interface DragHandleProps {
  name: string
  canMoveUp: boolean
  canMoveDown: boolean
  onMove: (direction: 'up' | 'down') => void
}

/**
 * The move handle of a rule or group. Moving is by menu (Move up / Move down), which also works
 * from the keyboard and on a phone; there is no pointer dragging (no drag-and-drop library).
 */
export function DragHandle({ name, canMoveUp, canMoveDown, onMove }: DragHandleProps) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          type="button"
          variant="ghost"
          size="icon-sm"
          className="max-sm:size-10"
          aria-label={`Move ${name}`}
        >
          <GripVertical aria-hidden />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent aria-label={`Move ${name}`}>
        <DropdownMenuItem
          disabled={!canMoveUp}
          onSelect={() => {
            onMove('up')
          }}
        >
          Move up
        </DropdownMenuItem>
        <DropdownMenuItem
          disabled={!canMoveDown}
          onSelect={() => {
            onMove('down')
          }}
        >
          Move down
        </DropdownMenuItem>
      </DropdownMenuContent>
    </DropdownMenu>
  )
}
