import { useContext, useState } from 'react'
import { UNSAFE_DataRouterContext, useBlocker } from 'react-router-dom'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

export interface LeaveGuardProps {
  /** True while there are edits that were not stored. */
  when: boolean
  /** Tries to store them; true when it worked. */
  onSave: () => boolean
}

function Blocker({ when, onSave }: LeaveGuardProps) {
  // Only leaving the page counts: a changed filter in the address (same path) must not open the dialog.
  const blocker = useBlocker(
    ({ currentLocation, nextLocation }) =>
      when && currentLocation.pathname !== nextLocation.pathname,
  )
  const [failed, setFailed] = useState(false)
  const blocked = blocker.state === 'blocked'
  return (
    <Dialog
      open={blocked}
      onOpenChange={(open) => {
        if (!open && blocked) blocker.reset()
      }}
    >
      <DialogContent showCloseButton={false}>
        <DialogHeader>
          <DialogTitle>Save as my scan?</DialogTitle>
          <DialogDescription>
            Your last changes could not be stored in this browser yet.
          </DialogDescription>
        </DialogHeader>
        {failed && (
          <p role="alert" className="text-sm text-destructive">
            It could not be saved. Your changes are still on this page.
          </p>
        )}
        <DialogFooter>
          <Button
            type="button"
            onClick={() => {
              if (onSave()) {
                setFailed(false)
                if (blocked) blocker.proceed()
              } else {
                setFailed(true)
              }
            }}
          >
            Save
          </Button>
          <Button
            type="button"
            variant="outline"
            onClick={() => {
              setFailed(false)
              if (blocked) blocker.proceed()
            }}
          >
            Discard
          </Button>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              setFailed(false)
              if (blocked) blocker.reset()
            }}
          >
            Stay
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}

/**
 * Asks "Save as my scan?" (Save / Discard / Stay) when the user leaves the page with edits that were
 * not stored. It needs a data router; under a plain router (tests, old setups) it does nothing, and
 * the page's beforeunload handler still covers closing the tab.
 */
export function LeaveGuard(props: LeaveGuardProps) {
  // react-router 7.18.7 (checked) has no public way to ask "is this a data router?"; useInRouterContext
  // is true for a plain router too, and useBlocker throws there. So this one UNSAFE_ export is read.
  const dataRouter = useContext(UNSAFE_DataRouterContext)
  return dataRouter === null ? null : <Blocker {...props} />
}
