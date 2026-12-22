import { LogIn, ShieldCheck } from 'lucide-react'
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
  /** Relative path to return to after Google OAuth finishes. */
  nextPath?: string
}

/** Server-side Google OAuth 2.0 sign-in dialog (Phase 3). */
export function SignInDialog({ open, onOpenChange, nextPath = '/dashboard' }: Props) {
  const loginHref = `/api/auth/google?next=${encodeURIComponent(nextPath)}`
  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />
            Sign in with Google
          </DialogTitle>
          <DialogDescription>
            Sign in to save private scans across devices, import browser scans, and access the
            backtester.
          </DialogDescription>
        </DialogHeader>
        <p className="text-sm text-muted-foreground">
          Guests can browse public starter scans, open adjusted stock charts, and run scans without
          signing in.
        </p>
        <DialogFooter>
          <Button
            variant="outline"
            onClick={() => {
              onOpenChange(false)
            }}
          >
            Cancel
          </Button>
          <Button asChild>
            <a href={loginHref}>
              <LogIn className="size-4" aria-hidden="true" />
              Continue with Google
            </a>
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
