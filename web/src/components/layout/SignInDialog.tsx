import { ShieldCheck } from 'lucide-react'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
}

/**
 * Placeholder Google sign-in modal for Phase 5A.
 * Server-side Google OAuth 2.0 is wired in Phase 3 after user tables and scan separation (Phase 2).
 */
export function SignInDialog({ open, onOpenChange }: Props) {
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />
            Sign in with Google
          </DialogTitle>
          <DialogDescription>
            Google sign-in is coming in the next release to save private scans across devices and
            access the backtester.
          </DialogDescription>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          You can still browse starter scans, open adjusted stock charts, and run scans right now
          without signing in. Scans you create today are stored locally in this browser.
        </p>
        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => {
              onOpenChange(false)
            }}
          >
            Got it
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
