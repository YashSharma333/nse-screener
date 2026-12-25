import { QueryClientContext } from '@tanstack/react-query'
import { useCallback, useContext, useEffect, useMemo, useRef, useState } from 'react'
import { Link, useLocation, useNavigate, useParams, useSearchParams } from 'react-router-dom'
import { apiPatch, apiPost } from '@/api/client'
import { ApiError } from '@/api/errors'
import { useAuthMe, useCatalog, useMeta, useMyScans as useServerScans, useScans } from '@/api/hooks'
import type { UserScanResponse } from '@/api/types'
import { SignInDialog } from '@/components/layout/SignInDialog'
import { useCheck } from '@/api/useCheck'
import { useScan } from '@/api/useScan'
import { ColumnMenu } from '@/components/results/ColumnMenu'
import { ResultsTable, sortRows, type SortState } from '@/components/results/ResultsTable'
import { RunBar } from '@/components/results/RunBar'
import { ZeroExplanation } from '@/components/results/ZeroExplanation'
import { HistoryPanel } from '@/components/results/HistoryPanel'
import { StockDrawer } from '@/components/stock/StockDrawer'
import type { SavedChoice } from '@/components/rules/AddMenu'
import { GroupView } from '@/components/rules/GroupView'
import { LeaveGuard } from '@/components/LeaveGuard'
import { Button } from '@/components/ui/button'
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogFooter,
  DialogHeader,
  DialogTitle,
} from '@/components/ui/dialog'
import { Input } from '@/components/ui/input'
import { formatDay } from '@/format/dates'
import { formatRupees } from '@/format/money'
import { useIsPhone } from '@/hooks/useMediaQuery'
import { useMessages } from '@/hooks/useMessages'
import { csvFileName, downloadText } from '@/lib/download'
import { toCsv } from '@/model/csv'
import { explainZero } from '@/model/explainZero'
import { shouldWarnOnLeave } from '@/model/guard'
import { createHistory, type History } from '@/model/history'
import { effectiveOnMap, hasOnCompare, trueFalsePaths } from '@/model/paths'
import { parseTree, type Node } from '@/model/tree'
import { decodeState, encodeState, formatSort, parseSort, type UrlState } from '@/model/urlState'
import { filterRows, seriesCounts } from '@/model/universe'
import { MAX_NAME, useMyScans } from '@/store/myScans'

/** New scans start empty so users aren't forced to delete a dummy rule first. */
const STARTER: Node = {
  type: 'group',
  mode: 'all',
  children: [],
}

const SEARCH_URL_DELAY_MS = 250

type Kind = 'new' | 'library' | 'mine'

interface Meta {
  kind: Kind
  name: string
  description: string
}

function clip(text: string, max: number): string {
  return Array.from(text).slice(0, max).join('')
}

function matchesSearch(symbol: string, search: string): boolean {
  const q = search.trim().toLowerCase()
  return q === '' || symbol.toLowerCase().includes(q)
}

interface WorkspaceProps {
  tree: Node
  meta: Meta
  onEdit: (next: Node) => void
  onSaveCopy: () => void
  history: { canUndo: boolean; canRedo: boolean; onUndo: () => void; onRedo: () => void }
  /** Edits that were not stored (a full or blocked browser store): leaving asks first. */
  unsaved: boolean
  /** Tries to store the current tree again; true when it worked. */
  onSaveNow: () => boolean
  /** A quiet line about the scan itself, e.g. that another tab changed it. */
  notice?: string | null
}

/** The screener once its tree is known (mounted only then, so the rule texts are fetched for a real tree). */
function Workspace({
  tree,
  meta,
  onEdit,
  onSaveCopy,
  history,
  unsaved,
  onSaveNow,
  notice = null,
}: WorkspaceProps) {
  const navigate = useNavigate()
  const [params, setParams] = useSearchParams()
  const apiMeta = useMeta()
  const catalogQuery = useCatalog()
  const catalog = catalogQuery.data
  const library = useScans().data
  const { scans: mine } = useMyScans()
  // Rules are editable once the catalog is known; the saved scans feed the "+" picker (only copied, never run here).
  const edit = useMemo(() => {
    if (catalog === undefined) return undefined
    const saved: SavedChoice[] = [
      ...(library ?? []).map((s) => ({
        id: s.id,
        name: s.name,
        source: 'Library' as const,
        condition: s.condition,
      })),
      ...mine.map((s) => ({
        id: s.id,
        name: s.name,
        source: 'My scans' as const,
        condition: s.condition,
      })),
    ]
    return { catalog, saved }
  }, [catalog, library, mine])
  const check = useCheck(tree)
  const scan = useScan()
  const { state, stale } = scan
  const result = state.result

  // Plain-English rule lines: the last good answer stays while the next one loads, so the page never flashes to "Rule 1".
  const texts = useMemo<ReadonlyMap<string, string>>(
    () => new Map(check.lines.map((l) => [l.path, l.text])),
    [check.lines],
  )

  // Ctrl+Z / Ctrl+Y / Ctrl+Shift+Z step through the edits, except while typing in a field or dialog,
  // with Alt, on a held key, or when something else already used the key. The listener is added once
  // and reads the newest undo and redo through refs.
  const undoRedo = useRef(history)
  useEffect(() => {
    undoRedo.current = history
  })
  useEffect(() => {
    const onKey = (e: KeyboardEvent) => {
      if (!(e.ctrlKey || e.metaKey) || e.altKey || e.repeat || e.defaultPrevented) return
      const target = e.target instanceof Element ? e.target : null
      if (
        target?.closest(
          'input, textarea, select, [role="dialog"], [role="listbox"], [role="menu"], [contenteditable]:not([contenteditable="false"])',
        )
      )
        return
      const key = e.key.toLowerCase()
      if (key === 'z' && !e.shiftKey) {
        e.preventDefault()
        undoRedo.current.onUndo()
      } else if (key === 'y' || (key === 'z' && e.shiftKey)) {
        e.preventDefault()
        undoRedo.current.onRedo()
      }
    }
    window.addEventListener('keydown', onKey)
    return () => {
      window.removeEventListener('keydown', onKey)
    }
  }, [])

  // Closing the tab with edits that were not stored asks first; otherwise never.
  useEffect(() => {
    if (!unsaved) return
    const onLeave = (e: BeforeUnloadEvent) => {
      e.preventDefault()
      // eslint-disable-next-line @typescript-eslint/no-deprecated -- some browsers only ask when this is set too
      e.returnValue = ''
    }
    window.addEventListener('beforeunload', onLeave)
    return () => {
      window.removeEventListener('beforeunload', onLeave)
    }
  }, [unsaved])

  // Filters live in the URL (replace, so Back does not step through every keystroke).
  const url = useMemo(() => decodeState(params.toString()), [params])
  const defaultSeries = apiMeta.data?.default_series
  const metaFailed = apiMeta.isError
  const metaSeries = apiMeta.data?.series
  const seriesKey = url.series.join(',')
  const stockKeys = result ? Object.keys(result.series_stocks).join(',') : ''
  // Depends on the content (keys), not on the array decodeState builds on every query change,
  // so typing in the search never recomputes the 3,000-row filter and sort.
  const series = useMemo(() => {
    const wanted = seriesKey === '' ? [] : seriesKey.split(',')
    // A code with no chip (?series=XX) is dropped once the series list is known.
    const known =
      metaSeries === undefined
        ? null
        : new Set([
            ...metaSeries.map((c) => c.code),
            ...(stockKeys === '' ? [] : stockKeys.split(',')),
          ])
    const kept = known === null ? wanted : wanted.filter((c) => known.has(c))
    if (kept.length > 0) return kept
    // Without the series list (the request failed) show every series the answer has.
    if (defaultSeries === undefined && metaFailed && stockKeys !== '') return stockKeys.split(',')
    return defaultSeries ?? []
  }, [seriesKey, metaSeries, stockKeys, defaultSeries, metaFailed])
  const setUrl = useCallback(
    (patch: Partial<UrlState>) => {
      const next = new URLSearchParams(encodeState({ ...url, ...patch }))
      const run = params.get('run')
      if (run !== null) next.set('run', run)
      setParams(next, { replace: true })
    },
    [url, params, setParams],
  )
  // The URL is the truth for EXTERNAL changes (a link, Back/Forward); typing and sorting are local
  // first and written to the URL later. react-router applies a navigation late (inside a transition),
  // so "did I write this?" is kept in refs, never in React state: `written` is what this page last
  // asked the URL to hold and `inflight` the values it wrote that have not shown up in the URL yet.
  const [searchText, setSearchText] = useState(url.search)
  const [sort, setSort] = useState<SortState | null>(() => parseSort(url.sort))
  const written = useRef({ search: url.search, sort: url.sort })
  const inflight = useRef<{ search: string[]; sort: Array<string | null> }>({
    search: [],
    sort: [],
  })
  // Counts external URL changes adopted; a pending debounced write from before one is dropped.
  const epoch = useRef(0)
  const latest = useRef({ url, setUrl })
  useEffect(() => {
    latest.current = { url, setUrl }
  })
  useEffect(() => {
    const list = inflight.current.search
    const at = list.indexOf(url.search)
    if (at >= 0) {
      list.splice(0, at + 1) // our own write has landed
      return
    }
    if (url.search === written.current.search) return
    written.current.search = url.search
    list.length = 0
    epoch.current += 1
    // adopting an external URL change
    setSearchText(url.search)
  }, [url.search])
  useEffect(() => {
    const list = inflight.current.sort
    const at = list.indexOf(url.sort)
    if (at >= 0) {
      list.splice(0, at + 1)
      return
    }
    if (url.sort === written.current.sort) return
    written.current.sort = url.sort
    list.length = 0
    epoch.current += 1
    // adopting an external URL change
    setSort(parseSort(url.sort))
  }, [url.sort])
  const searchTimer = useRef<ReturnType<typeof setTimeout> | null>(null)
  useEffect(
    () => () => {
      if (searchTimer.current !== null) clearTimeout(searchTimer.current)
    },
    [],
  )
  /** Writes search and/or sort on top of what this page last wrote (the rendered URL may be behind). */
  function writeUrl(patch: { search?: string; sort?: string | null }) {
    if (patch.search !== undefined) {
      // A write equal to the URL we see (with nothing else on its way) changes nothing, so it never lands.
      const moves = patch.search !== latest.current.url.search || inflight.current.search.length > 0
      written.current.search = patch.search
      if (moves) inflight.current.search.push(patch.search)
    }
    if (patch.sort !== undefined) {
      const moves = patch.sort !== latest.current.url.sort || inflight.current.sort.length > 0
      written.current.sort = patch.sort
      if (moves) inflight.current.sort.push(patch.sort)
    }
    latest.current.setUrl({ search: written.current.search, sort: written.current.sort })
  }
  function typeSearch(text: string) {
    setSearchText(text)
    if (searchTimer.current !== null) clearTimeout(searchTimer.current)
    const typedAt = epoch.current
    searchTimer.current = setTimeout(() => {
      searchTimer.current = null
      // An external URL change was adopted after this keystroke: that change wins.
      if (epoch.current !== typedAt) return
      writeUrl({ search: text })
    }, SEARCH_URL_DELAY_MS)
  }
  function changeSort(next: SortState | null) {
    setSort(next)
    writeUrl({ sort: formatSort(next) })
  }
  // The tree each shown result came from, so badges can say "before your last change".
  const [pendingTree, setPendingTree] = useState<Node | null>(null)
  const [ranTree, setRanTree] = useState<Node | null>(null)
  const [seenResult, setSeenResult] = useState(result)
  if (result !== seenResult) {
    setSeenResult(result)
    setRanTree(pendingTree)
  }
  const outdated = useMemo(
    () => ranTree !== null && JSON.stringify(ranTree) !== JSON.stringify(tree),
    [ranTree, tree],
  )

  const runnable = hasOnCompare(tree)
  const handleRun = useCallback(() => {
    setPendingTree(tree)
    scan.run(tree)
  }, [scan, tree])

  // ?run=1 runs once on load; the guard also covers StrictMode's second effect pass.
  const started = useRef(false)
  useEffect(() => {
    if (started.current || params.get('run') !== '1') return
    started.current = true
    const next = new URLSearchParams(params)
    next.delete('run')
    setParams(next, { replace: true })
    if (runnable) queueMicrotask(handleRun)
  }, [params, setParams, runnable, handleRun])

  const valueColumns = result?.value_columns
  const max = apiMeta.data?.value_columns_max
  const [chosen, setChosen] = useState<string[] | null>(null)
  const shownColumns = useMemo(() => {
    const all = valueColumns ?? []
    if (chosen === null) return max === undefined ? all : all.slice(0, max)
    return chosen.filter((c) => all.includes(c))
  }, [valueColumns, chosen, max])

  const seriesRows = useMemo(
    () => (result ? filterRows(result.rows, { series, minMarketCapCrore: null }) : []),
    [result, series],
  )
  const rows = useMemo(
    () => (result ? filterRows(result.rows, { series, minMarketCapCrore: url.minCap }) : []),
    [result, series, url.minCap],
  )

  const availableSeries = useMemo(() => {
    if (result) return seriesCounts(result.rows, result.series_stocks).map((c) => c.series)
    return (apiMeta.data?.series ?? []).map((s) => s.code)
  }, [result, apiMeta.data])

  const explanation = useMemo(() => {
    if (!result || seriesRows.length > 0) return null
    const base = ranTree ?? tree
    const on = effectiveOnMap(base)
    const parts = trueFalsePaths(base)
    const compares = new Set(parts.filter((p) => p.node.type === 'compare').map((p) => p.path))
    return explainZero({
      partCounts: result.part_counts,
      seriesStocks: result.series_stocks,
      selectedSeries: series,
      lines: parts.map((p) => ({
        path: p.path,
        text: texts.get(p.path) ?? (p.path === '' ? 'Rule' : `Rule ${p.path}`),
        on: on.get(p.path) ?? true,
      })),
      matchesInSelection: 0,
      isCompare: (path) => compares.has(path),
    })
  }, [result, seriesRows, ranTree, tree, series, texts])

  function toggleSeries(code: string) {
    const next = series.includes(code) ? series.filter((s) => s !== code) : [...series, code]
    if (next.length > 0) setUrl({ series: next })
  }

  const [openSymbol, setOpenSymbol] = useState<string | null>(null)
  // Matches (the scan table) or History (the stock-by-day grid). The History panel is built the
  // first time it is shown and then kept, so going back and forth loses neither view's answer.
  const [view, setView] = useState<'matches' | 'history'>('matches')
  const [historyShown, setHistoryShown] = useState(false)
  const [historySymbols, setHistorySymbols] = useState<string[]>([])
  const phone = useIsPhone()
  // The table's order (sorted, searched) is what ArrowUp and ArrowDown walk in the drawer.
  const drawerSymbols = useMemo(
    () =>
      sortRows(rows, sort)
        .filter((r) => matchesSearch(r.symbol, searchText))
        .map((r) => r.symbol),
    [rows, sort, searchText],
  )

  function downloadCsv() {
    if (!result) return
    const shown = sortRows(rows, sort).filter((r) => matchesSearch(r.symbol, searchText))
    downloadText(csvFileName(meta.name, result.day), toCsv(shown, shownColumns), 'text/csv')
  }

  const runDisabledReason = !runnable
    ? 'Every rule is switched off'
    : check.status === 'errors'
      ? (check.firstError ?? 'The rules have a problem')
      : check.status === 'checking'
        ? 'Checking the rules…'
        : undefined

  const dim = stale && state.phase !== 'running'
  // Settled = loaded or failed, so a failed series list never leaves the page on "Loading series…".
  const metaReady = apiMeta.data !== undefined || metaFailed
  const noSeries = result !== undefined && series.length === 0

  return (
    <div className="grid gap-4">
      <header className="grid gap-1">
        <div className="flex flex-wrap items-center gap-2">
          <h1 className="mr-auto text-xl font-semibold">{meta.name}</h1>
          {runnable && (
            <Button
              type="button"
              variant="outline"
              onClick={() => {
                void navigate('/backtests', {
                  state: { prefillName: meta.name, prefillEntry: tree },
                })
              }}
            >
              Backtest
            </Button>
          )}
          {(meta.kind === 'library' || meta.kind === 'new') && (
            <Button variant="outline" onClick={onSaveCopy}>
              {meta.kind === 'new' ? 'Save scan' : 'Save as my scan'}
            </Button>
          )}
        </div>
        {meta.description !== '' && (
          <p className="text-sm text-muted-foreground">{meta.description}</p>
        )}
        {meta.kind === 'library' && (
          <p className="text-sm text-muted-foreground">
            This is a library scan. Your first change saves a copy in My scans.
          </p>
        )}
      </header>

      {catalogQuery.isError && (
        <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
          <span>Editing is unavailable: the rule list did not load.</span>
          <Button
            type="button"
            variant="outline"
            size="sm"
            aria-label="Retry loading the rule list"
            onClick={() => {
              void catalogQuery.refetch()
            }}
          >
            Retry
          </Button>
        </div>
      )}
      <div className="flex flex-wrap items-center gap-2">
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!history.canUndo}
          onClick={history.onUndo}
        >
          Undo
        </Button>
        <Button
          type="button"
          variant="outline"
          size="sm"
          disabled={!history.canRedo}
          onClick={history.onRedo}
        >
          Redo
        </Button>
        {check.notice !== null && (
          <span role="status" className="text-sm text-muted-foreground">
            {check.notice}
          </span>
        )}
      </div>
      <LeaveGuard when={unsaved} onSave={onSaveNow} />
      <p role="status" className="text-sm text-muted-foreground">
        {notice}
      </p>
      <GroupView
        tree={tree}
        onChange={onEdit}
        errorsByPath={check.errorsByPath}
        rootErrors={check.rootErrors}
        edit={edit}
        lines={texts}
        partCounts={result?.part_counts}
        selectedSeries={series}
        seriesControl={{
          available: availableSeries,
          selected: series,
          onToggle: toggleSeries,
        }}
        outdated={outdated}
      />

      <RunBar
        phase={state.phase}
        elapsedSeconds={state.elapsedSeconds}
        attempt={state.attempt}
        onRun={handleRun}
        onCancel={() => {
          scan.cancel()
        }}
        disabledReason={runDisabledReason}
      />

      <div role="group" aria-label="View" className="flex gap-1">
        {(['matches', 'history'] as const).map((name) => (
          <Button
            key={name}
            type="button"
            size="sm"
            variant={view === name ? 'default' : 'outline'}
            aria-pressed={view === name}
            onClick={() => {
              setView(name)
              if (name === 'history') setHistoryShown(true)
            }}
          >
            {name === 'matches' ? 'Matches' : 'History'}
          </Button>
        ))}
      </div>

      {historyShown && (
        <div hidden={view !== 'history'}>
          <HistoryPanel
            condition={tree}
            series={series}
            disabledReason={runDisabledReason}
            minCapSet={url.minCap !== null}
            onOpenStock={setOpenSymbol}
            onSymbols={setHistorySymbols}
            activeSymbol={openSymbol}
          />
        </div>
      )}

      <div hidden={view === 'history'} className="grid gap-4">
        {state.phase === 'error' && state.error && (
          <div
            role="alert"
            className="flex flex-wrap items-center gap-2 rounded-md border border-red-300 bg-red-50 p-3 text-sm text-red-900 dark:border-red-800 dark:bg-red-950 dark:text-red-200"
          >
            <p>{state.error.detail}</p>
            <Button size="sm" variant="outline" onClick={handleRun}>
              Retry
            </Button>
          </div>
        )}

        {result && (
          <section aria-label="Results" className={dim ? 'grid gap-3 opacity-60' : 'grid gap-3'}>
            {dim && <p className="text-sm font-medium">Data updated. Run again.</p>}
            {metaFailed && (
              <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
                <p>
                  {apiMeta.error instanceof ApiError
                    ? apiMeta.error.detail
                    : 'The series list could not be loaded.'}{' '}
                  Series list unavailable: showing all series.
                </p>
                <Button
                  size="sm"
                  variant="outline"
                  onClick={() => {
                    void apiMeta.refetch()
                  }}
                >
                  Retry
                </Button>
              </div>
            )}
            {metaReady && (
              <p className="text-sm font-medium">
                {`${formatRupees(rows.length)} ${rows.length === 1 ? 'match' : 'matches'} · ${formatRupees(result.stocks_scanned)} stocks scanned · ${result.seconds.toFixed(1)} s · ${formatDay(result.day)}`}
              </p>
            )}
            {!metaReady ? (
              <p className="text-sm text-muted-foreground">Loading series…</p>
            ) : seriesRows.length === 0 && explanation !== null ? (
              <ZeroExplanation explanation={explanation} />
            ) : seriesRows.length === 0 ? (
              <p className="text-sm">
                {noSeries ? 'Choose at least one series.' : 'No stocks match these rules.'}
              </p>
            ) : (
              <>
                <div className="flex flex-col gap-2 sm:flex-row sm:flex-wrap sm:items-center">
                  <Input
                    aria-label="Search symbol"
                    placeholder="Search symbol"
                    className="sm:w-48"
                    value={searchText}
                    onChange={(e) => {
                      typeSearch(e.target.value)
                    }}
                  />
                  {!phone && (
                    <ColumnMenu
                      all={result.value_columns}
                      selected={shownColumns}
                      max={max}
                      onChange={setChosen}
                    />
                  )}
                  <Button variant="outline" onClick={downloadCsv}>
                    Download CSV
                  </Button>
                </div>
                {rows.length === 0 ? (
                  <p className="text-sm">
                    {`Minimum market cap ₹${(url.minCap ?? 0).toLocaleString('en-IN', { maximumFractionDigits: 2 })} cr removed ${formatRupees(seriesRows.length)} of ${formatRupees(seriesRows.length)} ${series.join(', ')} matches.`}
                  </p>
                ) : (
                  <ResultsTable
                    rows={rows}
                    valueColumns={shownColumns}
                    sort={sort}
                    onSortChange={(next) => {
                      changeSort(next)
                    }}
                    onOpenStock={setOpenSymbol}
                    search={searchText}
                    activeSymbol={openSymbol}
                  />
                )}
              </>
            )}
          </section>
        )}
      </div>
      <StockDrawer
        symbol={openSymbol}
        condition={view === 'history' ? tree : (ranTree ?? tree)}
        symbols={view === 'history' ? historySymbols : drawerSymbols}
        onSymbolChange={setOpenSymbol}
        onClose={() => {
          setOpenSymbol(null)
        }}
      />
    </div>
  )
}

/** A page state with no scan yet; it still carries the page's single h1. */
function Message({ title, text }: { title: string; text: string }) {
  return (
    <div className="grid gap-2">
      <h1 className="text-xl font-semibold">{title}</h1>
      <p className="text-sm">{text}</p>
    </div>
  )
}

function NotFoundScan() {
  return (
    <div className="grid gap-2">
      <h1 className="text-xl font-semibold">Scan not found</h1>
      <p className="text-sm">We cannot find that scan.</p>
      <Link to="/dashboard" className="text-sm underline">
        Back to Scans
      </Link>
    </div>
  )
}

interface BodyProps {
  id: string
  /** Tells the wrapper the next id is ours, so it keeps this page (tree, last result) instead of resetting. */
  onAdopt: (id: string) => void
}

function ScreenerBody({ id, onAdopt }: BodyProps) {
  const navigate = useNavigate()
  const location = useLocation()
  const messages = useMessages()
  const queryClient = useContext(QueryClientContext)
  const library = useScans()
  const auth = useAuthMe()
  const serverScans = useServerScans(auth.data != null)
  const { scans: mine, add, update, problem, retrySave } = useMyScans()
  // Every edit is one history entry; undo and redo work across the first-edit copy of a library scan.
  const [history, setHistory] = useState<History<Node> | null>(null)
  // The tree the page opened with: what is safe if storing the edits fails.
  const [opened, setOpened] = useState<Node | null>(null)
  const [saveFailed, setSaveFailed] = useState(false)
  // The copy made by the first edit: until the address shows its id, later edits go to it, not to a new copy.
  const copiedId = useRef<string | null>(null)
  // The text of the tree this tab last stored, to tell its own writes from another tab's.
  const [lastSaved, setLastSaved] = useState<string | null>(null)
  const [changedElsewhere, setChangedElsewhere] = useState(false)
  const [saveDialogOpen, setSaveDialogOpen] = useState(false)
  const [signInOpen, setSignInOpen] = useState(false)
  const [saveName, setSaveName] = useState('')
  const tree = history?.present ?? null
  const setTree = (next: Node) => {
    setHistory((h) => (h ?? createHistory(next)).push(next))
  }

  const isMine = id.startsWith('my-')
  const isDb = id.startsWith('db-')
  const dbNumericId = isDb ? Number(id.slice(3)) : null
  const dbScan = isDb ? serverScans.data?.find((s) => s.id === dbNumericId) : undefined
  const mineScan = isMine ? mine.find((s) => s.id === id) : undefined
  const libScan =
    !isMine && !isDb && id !== 'new' ? library.data?.find((s) => s.id === id) : undefined

  let meta: Meta | null = null
  let initial: Node | null = null
  let unreadable = false
  if (id === 'new') {
    meta = { kind: 'new', name: 'Untitled scan', description: '' }
    initial = STARTER
  } else if (dbScan) {
    meta = { kind: 'mine', name: dbScan.name, description: dbScan.description }
    const parsed = parseTree(dbScan.condition)
    if (parsed.ok) initial = parsed.tree
    else unreadable = true
  } else if (mineScan) {
    meta = { kind: 'mine', name: mineScan.name, description: mineScan.description }
    initial = mineScan.condition
  } else if (libScan) {
    meta = { kind: 'library', name: libScan.name, description: libScan.description }
    const parsed = parseTree(libScan.condition)
    if (parsed.ok) initial = parsed.tree
    else unreadable = true
  }
  if (history === null && initial !== null) {
    setHistory(createHistory(initial))
    setOpened(initial)
  }

  // Another tab changed this My scan: show its version (nothing of it is overwritten) and say so.
  if (mineScan !== undefined && history !== null) {
    const stored = JSON.stringify(mineScan.condition)
    if (
      stored !== JSON.stringify(history.present) &&
      stored !== lastSaved &&
      stored !== JSON.stringify(opened)
    ) {
      setHistory(createHistory(mineScan.condition))
      setOpened(mineScan.condition)
      setLastSaved(stored)
      setChangedElsewhere(true)
    }
  }

  const copyWith = (next: Node, customName?: string) => {
    if (copiedId.current !== null) {
      setTree(next)
      persist(next, copiedId.current)
      return
    }
    if (meta === null || meta.kind === 'mine') return
    const fallbackName = meta.kind === 'library' ? clip(`Copy of ${meta.name}`, MAX_NAME) : meta.name
    const chosen = customName?.trim() ?? ''
    const name = clip(chosen !== '' ? chosen : fallbackName, MAX_NAME)
    const created = add(name, meta.description, next, meta.kind === 'library' ? id : undefined)
    copiedId.current = created.id
    setLastSaved(JSON.stringify(next))
    onAdopt(created.id)
    setTree(next)
    void navigate(`/scan/${created.id}${location.search}`, { replace: true })
  }

  function openSaveDialog() {
    if (meta === null) return
    if (auth.data == null) {
      setSignInOpen(true)
      return
    }
    const suggested = meta.kind === 'library' ? clip(`Copy of ${meta.name}`, MAX_NAME) : ''
    setSaveName(suggested)
    setSaveDialogOpen(true)
  }

  /** Saves a new scan to the user's server account (falls back to localStorage only if offline/unconfigured). */
  const saveNamedScan = (next: Node, customName?: string) => {
    if (meta === null || meta.kind === 'mine') return
    const fallbackName = meta.kind === 'library' ? clip(`Copy of ${meta.name}`, MAX_NAME) : meta.name
    const chosen = customName?.trim() ?? ''
    const name = clip(chosen !== '' ? chosen : fallbackName, MAX_NAME)
    if (auth.data != null) {
      void apiPost<UserScanResponse>('/api/scans', {
        name,
        description: meta.description,
        condition: next,
        series_default: 'EQ',
      })
        .then((res) => {
          const nextId = `db-${String(res.id)}`
          copiedId.current = nextId
          setLastSaved(JSON.stringify(next))
          onAdopt(nextId)
          setTree(next)
          if (queryClient) {
            void queryClient.invalidateQueries({ queryKey: ['my-scans'] })
          }
          messages.push('success', `Saved "${res.name}" to your account.`)
          void navigate(`/scan/${nextId}${location.search}`, { replace: true })
        })
        .catch(() => {
          copyWith(next, customName)
        })
      return
    }
    copyWith(next, customName)
  }

  /** Stores a tree in the open My scan (server `PATCH` for `db-*` scans, localStorage for `my-*`). */
  const persist = (next: Node, target = id): boolean => {
    if (target.startsWith('db-')) {
      const numericId = Number(target.slice(3))
      setLastSaved(JSON.stringify(next))
      void apiPatch<UserScanResponse>(`/api/scans/${String(numericId)}`, { condition: next })
        .then(() => {
          setSaveFailed(false)
          if (queryClient) {
            void queryClient.invalidateQueries({ queryKey: ['my-scans'] })
          }
        })
        .catch(() => {
          setSaveFailed(true)
          messages.push('error', 'Your change could not be saved to your account.')
        })
      return true
    }
    const stored = mine.find((m) => m.id === target)?.condition
    if (stored !== undefined && JSON.stringify(stored) === JSON.stringify(next)) {
      setSaveFailed(false)
      return true
    }
    setLastSaved(JSON.stringify(next))
    const ok = update(target, { condition: next }) !== null
    setSaveFailed(!ok)
    if (!ok) messages.push('error', 'Your change could not be saved. It is kept on this page only.')
    return ok
  }

  const onEdit = (next: Node) => {
    if (meta?.kind === 'mine') {
      setTree(next)
      persist(next)
    } else if (meta?.kind === 'new') {
      // Keep unsaved new scans in memory only; never pollute Dashboard until Save is clicked.
      setTree(next)
      if (copiedId.current !== null) persist(next, copiedId.current)
    } else {
      copyWith(next)
    }
  }

  const step = (to: History<Node>) => {
    setHistory(to)
    if (meta?.kind === 'mine') persist(to.present)
    else if (copiedId.current !== null) persist(to.present, copiedId.current)
  }
  const onUndo = () => {
    if (history?.canUndo === true) step(history.undo())
  }
  const onRedo = () => {
    if (history?.canRedo === true) step(history.redo())
  }

  if (isMine && !mineScan) return <NotFoundScan />
  if (isDb) {
    if (serverScans.isPending) return <Message title="Scan" text="Loading scan…" />
    if (serverScans.isError) return <NotFoundScan />
    if (!dbScan) return <NotFoundScan />
  }
  if (!isMine && !isDb && id !== 'new') {
    if (library.isPending) return <Message title="Scan" text="Loading scan…" />
    if (library.isError) {
      return (
        <div className="grid gap-2">
          <h1 className="text-xl font-semibold">Scan</h1>
          <div role="alert" className="flex flex-wrap items-center gap-2 text-sm">
            <p>The scan could not be loaded.</p>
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
        </div>
      )
    }
    if (!libScan) return <NotFoundScan />
  }
  if (unreadable)
    return <Message title="Scan cannot be opened" text="This scan cannot be opened by this page." />
  if (tree === null || meta === null) return <Message title="Scan" text="Loading scan…" />
  return (
    <>
      <Workspace
        tree={tree}
        meta={meta}
        onEdit={onEdit}
        onSaveCopy={openSaveDialog}
        history={{
          canUndo: history?.canUndo === true,
          canRedo: history?.canRedo === true,
          onUndo,
          onRedo,
        }}
        notice={
          changedElsewhere
            ? 'This scan was changed in another tab. Showing the latest version.'
            : null
        }
        unsaved={shouldWarnOnLeave(problem !== null || saveFailed ? opened : tree, tree)}
        onSaveNow={() => {
          if (meta.kind !== 'mine') {
            // a new or library scan: store the copy now (nothing to do while it is still untouched)
            if (opened === null || JSON.stringify(opened) === JSON.stringify(tree)) return true
            copyWith(tree)
            return retrySave()
          }
          // a My scan: update it, then write the list to storage again if the last write failed
          return persist(tree) && (problem === null && !saveFailed ? true : retrySave())
        }}
      />
      <Dialog open={saveDialogOpen} onOpenChange={setSaveDialogOpen}>
        <DialogContent className="sm:max-w-md">
          <DialogHeader>
            <DialogTitle>Save scan</DialogTitle>
            <DialogDescription>Enter a name for your saved scan.</DialogDescription>
          </DialogHeader>
          <form
            className="grid gap-4"
            onSubmit={(e) => {
              e.preventDefault()
              setSaveDialogOpen(false)
              saveNamedScan(tree, saveName)
            }}
          >
            <div className="grid gap-1 text-sm">
              <label htmlFor="save-scan-name">Scan name</label>
              <Input
                id="save-scan-name"
                maxLength={MAX_NAME}
                value={saveName}
                placeholder="e.g. Momentum Breakout"
                onChange={(e) => {
                  setSaveName(e.target.value)
                }}
              />
            </div>
            <DialogFooter>
              <Button
                type="button"
                variant="outline"
                onClick={() => {
                  setSaveDialogOpen(false)
                }}
              >
                Cancel
              </Button>
              <Button type="submit">Save</Button>
            </DialogFooter>
          </form>
        </DialogContent>
      </Dialog>
      <SignInDialog open={signInOpen} onOpenChange={setSignInOpen} nextPath={location.pathname} />
    </>
  )
}

export default function Screener() {
  const { id = '' } = useParams()
  const [session, setSession] = useState({ id, key: 0, adopted: null as string | null })
  // A new scan id means a fresh page; the id we just created for the first edit keeps this one.
  if (session.id !== id) {
    setSession((s) =>
      s.adopted === id ? { ...s, id, adopted: null } : { id, key: s.key + 1, adopted: null },
    )
  }
  const onAdopt = useCallback((next: string) => {
    setSession((s) => ({ ...s, adopted: next }))
  }, [])
  return <ScreenerBody key={session.key} id={id} onAdopt={onAdopt} />
}
