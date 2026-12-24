import { Download, Upload } from 'lucide-react'
import { useMemo, useState } from 'react'
import { apiPost } from '@/api/client'
import { useAuthMe, useHealth, useMyScans, useScans } from '@/api/hooks'
import type { UserScanImportResponse } from '@/api/types'
import { ApiError } from '@/api/errors'
import { ImportDialog } from '@/components/scans/ImportDialog'
import { NewScanButton } from '@/components/scans/NewScanButton'
import { ScanList } from '@/components/scans/ScanList'
import type { CardScan } from '@/components/scans/types'
import { Button } from '@/components/ui/button'
import { useMessages } from '@/hooks/useMessages'
import { downloadText } from '@/lib/download'
import { parseTree } from '@/model/tree'
import { useMyScans as useMyScansStore } from '@/store/myScans'

function SkeletonCards() {
  return (
    <div
      aria-busy="true"
      aria-label="Loading scans"
      role="region"
      className="grid gap-3 md:grid-cols-2"
    >
      {[0, 1, 2, 3].map((i) => (
        <div key={i} className="h-32 animate-pulse rounded-lg border bg-muted" />
      ))}
    </div>
  )
}

export default function Dashboard() {
  const library = useScans()
  const health = useHealth()
  const auth = useAuthMe()
  const isSignedIn = auth.data != null
  const serverScans = useMyScans(isSignedIn)
  const messages = useMessages()
  const { scans: mine, problem, exportAll } = useMyScansStore()
  const [importing, setImporting] = useState(false)
  const [migrating, setMigrating] = useState(false)

  async function migrateLocalScans() {
    setMigrating(true)
    try {
      const payload = {
        scans: mine.map((s) => ({
          source_key: s.id,
          name: s.name,
          description: s.description,
          condition: s.condition,
          series_default: 'EQ',
        })),
      }
      const res = await apiPost<UserScanImportResponse>('/api/scans/import', payload)
      messages.push(
        'success',
        `Saved ${String(res.imported)} scan${res.imported === 1 ? '' : 's'} to your account (${String(res.skipped)} already saved).`,
      )
      void serverScans.refetch()
    } catch (error) {
      messages.push(
        'error',
        error instanceof ApiError ? error.detail : 'Could not import browser scans.',
      )
    } finally {
      setMigrating(false)
    }
  }

  const { starterCards, myCards, skipped } = useMemo(() => {
    const starter: CardScan[] = []
    const privateCards: CardScan[] = []
    let skipped = 0
    for (const s of library.data ?? []) {
      // A library condition this app cannot read is left out (and counted) rather than shown half-working.
      const tree = parseTree(s.condition)
      if (!tree.ok) {
        skipped += 1
        continue
      }
      starter.push({
        kind: 'library',
        id: s.id,
        name: s.name,
        description: s.description,
        condition: tree.tree,
        lines: s.lines,
        lastCount: s.last_count,
      })
    }
    if (isSignedIn) {
      for (const s of serverScans.data ?? []) {
        const tree = parseTree(s.condition)
        if (!tree.ok) continue
        privateCards.push({
          kind: 'library',
          id: String(s.id),
          name: s.name,
          description: s.description,
          condition: tree.tree,
          lines: s.lines,
          lastCount: null,
        })
      }
    }
    const newestFirst = [...mine].sort((a, b) => b.updatedAt.localeCompare(a.updatedAt))
    for (const s of newestFirst) {
      privateCards.push({
        kind: 'mine',
        id: s.id,
        name: s.name,
        description: s.description,
        condition: s.condition,
      })
    }
    return { starterCards: starter, myCards: privateCards, skipped }
  }, [library.data, isSignedIn, serverScans.data, mine])

  const cards = useMemo(() => [...starterCards, ...myCards], [starterCards, myCards])

  const loading = library.isPending
  const failed = library.isError
  const empty = !loading && !failed && cards.length === 0 && skipped === 0

  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-2">
        <h1 className="mr-auto text-xl font-semibold">Scans</h1>
        <NewScanButton />
        <Button
          variant="outline"
          onClick={() => {
            setImporting(true)
          }}
        >
          <Upload aria-hidden="true" />
          Import JSON
        </Button>
        <Button
          variant="outline"
          disabled={mine.length === 0}
          onClick={() => {
            downloadText('nse-my-scans-backup.json', exportAll())
          }}
        >
          <Download aria-hidden="true" />
          Download all (backup)
        </Button>
        {auth.data != null && mine.length > 0 && (
          <Button
            variant="secondary"
            disabled={migrating}
            onClick={() => {
              void migrateLocalScans()
            }}
          >
            {migrating
              ? 'Saving…'
              : `Save browser scans (${String(mine.length)})`}
          </Button>
        )}
      </div>
      {problem !== null && (
        <p
          role="status"
          className="rounded-md border border-amber-300 bg-amber-50 p-2 text-sm text-amber-900 dark:border-amber-700 dark:bg-amber-950 dark:text-amber-200"
        >
          {problem}
        </p>
      )}
      {failed && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <p>
            {library.error instanceof ApiError
              ? library.error.detail
              : 'The library scans could not be loaded.'}
          </p>
          <Button
            size="sm"
            variant="outline"
            onClick={() => {
              void library.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      )}
      {skipped > 0 && (
        <p role="status" className="text-sm text-muted-foreground">
          {String(skipped)} library {skipped === 1 ? 'scan' : 'scans'} could not be shown.
        </p>
      )}
      {loading && <SkeletonCards />}
      {empty && (
        <p className="text-sm text-muted-foreground">
          No scans yet. Start with + New scan or import a JSON file.
        </p>
      )}
      {!isSignedIn && cards.length > 0 && (
        <ScanList scans={cards} dataDate={health.data?.data_date ?? null} />
      )}
      {isSignedIn && (
        <div className="grid gap-6">
          <section aria-label="My Scans" className="grid gap-3">
            <h2 className="text-base font-semibold">My Scans</h2>
            {serverScans.isPending && <SkeletonCards />}
            {serverScans.isError && (
              <p role="alert" className="text-sm text-red-700 dark:text-red-400">
                Could not load your saved scans.
              </p>
            )}
            {!serverScans.isPending && !serverScans.isError && myCards.length === 0 && (
              <p className="text-sm text-muted-foreground">
                No private scans yet. Click + New scan and save it to your account.
              </p>
            )}
            {myCards.length > 0 && (
              <ScanList scans={myCards} dataDate={health.data?.data_date ?? null} />
            )}
          </section>
          <section aria-label="Starter Templates" className="grid gap-3">
            <h2 className="text-base font-semibold">Starter Templates</h2>
            {starterCards.length > 0 && (
              <ScanList scans={starterCards} dataDate={health.data?.data_date ?? null} />
            )}
          </section>
        </div>
      )}
      <ImportDialog open={importing} onOpenChange={setImporting} />
    </div>
  )
}
