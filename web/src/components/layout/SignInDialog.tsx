import { QueryClientContext } from '@tanstack/react-query'
import { LogIn, ShieldCheck } from 'lucide-react'
import { useContext, useState, type SyntheticEvent } from 'react'
import { apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import type { AuthUser } from '@/api/types'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { cn } from '@/lib/utils'

interface Props {
  open: boolean
  onOpenChange: (open: boolean) => void
  /** Relative path to return to after Google OAuth finishes. */
  nextPath?: string
}

type Mode = 'login' | 'register'

/** Built-in email/password sign-in & sign-up dialog alongside Google OAuth 2.0. */
export function SignInDialog({ open, onOpenChange, nextPath = '/dashboard' }: Props) {
  const queryClient = useContext(QueryClientContext)
  const [mode, setMode] = useState<Mode>('login')
  const [name, setName] = useState('')
  const [email, setEmail] = useState('')
  const [password, setPassword] = useState('')
  const [error, setError] = useState<string | null>(null)
  const [busy, setBusy] = useState(false)

  const loginHref = `/api/auth/google?next=${encodeURIComponent(nextPath)}`

  function switchMode(next: Mode) {
    setMode(next)
    setError(null)
  }

  async function onSubmit(event: SyntheticEvent<HTMLFormElement>) {
    event.preventDefault()
    setError(null)
    setBusy(true)
    try {
      const endpoint = mode === 'login' ? '/api/auth/login' : '/api/auth/register'
      const body =
        mode === 'login'
          ? { email: email.trim(), password }
          : { email: email.trim(), password, name: name.trim() }
      const user = await apiPost<AuthUser>(endpoint, body)
      if (queryClient) {
        queryClient.setQueryData(['auth-me'], user)
        await Promise.all([
          queryClient.invalidateQueries({ queryKey: ['my-scans'] }),
          queryClient.invalidateQueries({ queryKey: ['backtests'] }),
          queryClient.invalidateQueries({ queryKey: ['backtest-jobs'] }),
        ])
      }
      setPassword('')
      onOpenChange(false)
    } catch (err) {
      setError(
        err instanceof ApiError
          ? err.detail
          : mode === 'login'
            ? 'Could not sign in. Please try again.'
            : 'Could not create your account. Please try again.',
      )
    } finally {
      setBusy(false)
    }
  }

  return (
    <Dialog open={open} onOpenChange={onOpenChange}>
      <DialogContent>
        <DialogHeader>
          <DialogTitle className="flex items-center gap-2">
            <ShieldCheck className="size-4 text-muted-foreground" aria-hidden="true" />
            {mode === 'login' ? 'Sign in' : 'Create account'}
          </DialogTitle>
          <DialogDescription>
            Sign in to save private scans across devices, import browser scans, and run private
            backtests.
          </DialogDescription>
        </DialogHeader>

        <div role="tablist" aria-label="Authentication method" className="grid grid-cols-2 gap-1 rounded-md bg-muted p-1">
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'login'}
            className={cn(
              'rounded px-3 py-1.5 text-sm font-medium transition-colors',
              mode === 'login'
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            )}
            onClick={() => {
              switchMode('login')
            }}
          >
            Sign in
          </button>
          <button
            type="button"
            role="tab"
            aria-selected={mode === 'register'}
            className={cn(
              'rounded px-3 py-1.5 text-sm font-medium transition-colors',
              mode === 'register'
                ? 'bg-background text-foreground shadow-sm'
                : 'text-muted-foreground hover:text-foreground',
            )}
            onClick={() => {
              switchMode('register')
            }}
          >
            Create account
          </button>
        </div>

        <form
          className="grid gap-3"
          onSubmit={(e) => {
            void onSubmit(e)
          }}
        >
          {mode === 'register' && (
            <label className="grid gap-1 text-sm">
              <span>Name (optional)</span>
              <input
                type="text"
                autoComplete="name"
                value={name}
                onChange={(e) => {
                  setName(e.target.value)
                }}
                placeholder="Your name"
                className="rounded-md border bg-background px-3 py-2 text-sm"
              />
            </label>
          )}
          <label className="grid gap-1 text-sm">
            <span>Email</span>
            <input
              type="email"
              required
              autoComplete="email"
              value={email}
              onChange={(e) => {
                setEmail(e.target.value)
              }}
              placeholder="you@example.com"
              className="rounded-md border bg-background px-3 py-2 text-sm"
            />
          </label>
          <label className="grid gap-1 text-sm">
            <span>Password</span>
            <input
              type="password"
              required
              minLength={mode === 'register' ? 8 : undefined}
              autoComplete={mode === 'login' ? 'current-password' : 'new-password'}
              value={password}
              onChange={(e) => {
                setPassword(e.target.value)
              }}
              placeholder={mode === 'register' ? 'At least 8 characters' : 'Your password'}
              className="rounded-md border bg-background px-3 py-2 text-sm"
            />
          </label>
          {error !== null && (
            <p role="alert" className="text-sm text-red-700 dark:text-red-400">
              {error}
            </p>
          )}
          <Button type="submit" disabled={busy}>
            {busy
              ? mode === 'login'
                ? 'Signing in…'
                : 'Creating account…'
              : mode === 'login'
                ? 'Sign in with email'
                : 'Create account'}
          </Button>
        </form>

        <div className="relative py-1 text-center text-xs text-muted-foreground">
          <span className="absolute inset-x-0 top-1/2 border-t" aria-hidden="true" />
          <span className="relative bg-background px-2">or</span>
        </div>

        <Button asChild variant="outline">
          <a href={loginHref}>
            <LogIn className="size-4" aria-hidden="true" />
            Continue with Google
          </a>
        </Button>

        <DialogFooter>
          <Button
            type="button"
            variant="ghost"
            onClick={() => {
              onOpenChange(false)
            }}
          >
            Cancel
          </Button>
        </DialogFooter>
      </DialogContent>
    </Dialog>
  )
}
