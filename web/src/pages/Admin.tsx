import { ShieldCheck } from 'lucide-react'
import { Link } from 'react-router-dom'
import { ApiError } from '@/api/errors'
import { useAdminOverview, useAuthMe } from '@/api/hooks'
import { Button } from '@/components/ui/button'
import { formatDay } from '@/format/dates'

function formatTimestamp(iso: string | null | undefined): string {
  if (!iso) return 'Never'
  const datePart = iso.slice(0, 10)
  return formatDay(datePart)
}

export default function Admin() {
  const auth = useAuthMe()
  const isOwner = auth.data?.role === 'owner'
  const overview = useAdminOverview(isOwner)

  if (auth.isPending) {
    return (
      <div className="grid gap-4">
        <h1 className="text-xl font-semibold">Admin</h1>
        <p className="text-sm text-muted-foreground">Checking access…</p>
      </div>
    )
  }

  if (!auth.data) {
    return (
      <div className="grid gap-4">
        <h1 className="text-xl font-semibold">Admin</h1>
        <p role="alert" className="text-sm text-muted-foreground">
          Sign in with the owner account to view the admin overview.
        </p>
      </div>
    )
  }

  if (!isOwner) {
    return (
      <div className="grid gap-4">
        <h1 className="text-xl font-semibold">Admin</h1>
        <p role="alert" className="text-sm text-muted-foreground">
          Owner access required.
        </p>
      </div>
    )
  }

  const data = overview.data

  return (
    <div className="grid gap-5">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto flex items-center gap-2 text-xl font-semibold">
          <ShieldCheck className="size-5 text-muted-foreground" aria-hidden="true" />
          Admin
        </h1>
        <Button asChild variant="outline" size="sm">
          <Link to="/backtests">Backtester</Link>
        </Button>
        <Button asChild variant="outline" size="sm">
          <Link to="/dashboard">Dashboard</Link>
        </Button>
      </div>

      {overview.isPending && (
        <p role="status" className="text-sm text-muted-foreground">
          Loading overview…
        </p>
      )}

      {overview.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p>
            {overview.error instanceof ApiError
              ? overview.error.detail
              : 'Could not load the admin overview.'}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void overview.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      )}

      {data && (
        <>
          <div className="grid gap-3 sm:grid-cols-3">
            <div className="rounded-lg border bg-card p-4">
              <p className="text-xs text-muted-foreground">Total users</p>
              <p className="mt-1 text-2xl font-semibold">{String(data.total_users)}</p>
            </div>
            <div className="rounded-lg border bg-card p-4">
              <p className="text-xs text-muted-foreground">Private saved scans</p>
              <p className="mt-1 text-2xl font-semibold">{String(data.total_scans)}</p>
            </div>
            <div className="rounded-lg border bg-card p-4">
              <p className="text-xs text-muted-foreground">Backtest jobs</p>
              <p className="mt-1 text-2xl font-semibold">{String(data.total_jobs)}</p>
            </div>
          </div>

          <section aria-label="Accounts" className="grid gap-2">
            <h2 className="text-base font-semibold">Accounts</h2>
            <div className="overflow-x-auto rounded-lg border">
              <table className="w-full text-left text-sm">
                <thead className="border-b bg-muted/50 text-xs text-muted-foreground">
                  <tr>
                    <th className="px-3 py-2 font-medium">Email</th>
                    <th className="px-3 py-2 font-medium">Name</th>
                    <th className="px-3 py-2 font-medium">Role</th>
                    <th className="px-3 py-2 text-right font-medium">Scans</th>
                    <th className="px-3 py-2 text-right font-medium">Jobs</th>
                    <th className="px-3 py-2 font-medium">Last login</th>
                  </tr>
                </thead>
                <tbody className="divide-y">
                  {data.users.map((u) => (
                    <tr key={u.id}>
                      <td className="px-3 py-2 font-medium">{u.email}</td>
                      <td className="px-3 py-2 text-muted-foreground">{u.name || '—'}</td>
                      <td className="px-3 py-2">
                        <span className="rounded bg-muted px-1.5 py-0.5 text-xs">{u.role}</span>
                      </td>
                      <td className="px-3 py-2 text-right tabular-nums">{String(u.scan_count)}</td>
                      <td className="px-3 py-2 text-right tabular-nums">{String(u.job_count)}</td>
                      <td className="px-3 py-2 text-muted-foreground">
                        {formatTimestamp(u.last_login_at)}
                      </td>
                    </tr>
                  ))}
                </tbody>
              </table>
            </div>
          </section>
        </>
      )}
    </div>
  )
}
