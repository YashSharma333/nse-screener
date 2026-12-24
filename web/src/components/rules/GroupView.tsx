import { ClipboardPaste, Copy, CopyPlus, Trash2 } from 'lucide-react'
import { memo, useCallback, useEffect, useMemo, useRef, useState } from 'react'
import { AddMenu, type SavedChoice } from './AddMenu'
import { DragHandle } from './DragHandle'
import { NoteEditor } from './NoteEditor'
import { PassBadge } from './PassBadge'
import { RuleLine, type RuleStage } from './RuleLine'
import { RuleRow } from './RuleRow'
import { WordButton } from './WordButton'
import { Popover, PopoverContent, PopoverTrigger } from '@/components/ui/popover'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import type { CatalogResponse } from '@/api/types'
import { Button } from '@/components/ui/button'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'
import { copyNode, pasteNode } from '@/model/clipboard'
import {
  duplicateAt,
  insertAt,
  moveTo,
  removeAt,
  replaceAt,
  setEnabled,
  setGroupMode,
  setGroupNegate,
  setNote,
} from '@/model/edit'
import { DISPLAY_GROUP_MODES, MODE_LABELS, normalizeGroupMode } from '@/model/groupModes'
import { childPath, effectiveOnMap, getAt, parsePath, type Path } from '@/model/paths'
import { countParts, MAX_PARTS, type GroupMode, type GroupNode, type Node } from '@/model/tree'

export { MODE_LABELS }

export interface SeriesControl {
  available: string[]
  selected: string[]
  onToggle: (series: string) => void
}

export interface GroupViewProps {
  tree: Node
  onChange: (next: Node) => void
  /** Plain-English text per path (from the API); a path without text shows "Rule <path>". */
  lines: ReadonlyMap<Path, string>
  /** `part_counts` of the last run; undefined before the first run. */
  partCounts: Record<string, Record<string, number>> | undefined
  selectedSeries: string[]
  /** Optional segment picker rendered inside the root group header (`in [EQ] segment:`). */
  seriesControl?: SeriesControl
  /** The tree was edited after the run the counts belong to. */
  outdated: boolean
  /** Messages from the live check per rule path: the rule is outlined and the text shows under it. */
  errorsByPath?: Record<string, string[]>
  /** Messages about the whole condition, shown above the group. */
  rootErrors?: string[]
  /** Present when the scan can be edited: rules become clickable words, groups get + and paste. */
  edit?: { catalog: CatalogResponse; saved: readonly SavedChoice[] }
}

interface Ctx extends Omit<GroupViewProps, 'tree' | 'onChange' | 'rootErrors'> {
  root: Node
  apply: (next: Node, adding?: boolean) => void
  say: (text: string | null) => void
  paste: (path: Path) => void
  pasting: boolean
  on: ReadonlyMap<Path, boolean>
  titles: ReadonlyMap<Path, string>
  pending: ReadonlyMap<Path, RuleStage>
  setStage: (path: Path, stage: RuleStage) => void
}

function groupTitles(root: Node): Map<Path, string> {
  const titles = new Map<Path, string>()
  const stack: Array<{ path: Path; node: Node; number: string }> = [
    { path: '', node: root, number: '' },
  ]
  while (stack.length > 0) {
    const { path, node, number } = stack.pop() as (typeof stack)[number]
    if (node.type !== 'group') continue
    if (path !== '') titles.set(path, node.label ?? `Group ${number}`)
    else titles.set(path, node.label ?? 'All rules')
    let seen = 0
    const found: typeof stack = []
    node.children.forEach((child, i) => {
      if (child.type !== 'group') return
      seen += 1
      found.push({
        path: childPath(path, i),
        node: child,
        number: number === '' ? String(seen) : `${number}.${String(seen)}`,
      })
    })
    for (let i = found.length - 1; i >= 0; i--) stack.push(found[i] as (typeof stack)[number])
  }
  return titles
}

function SegmentSelector({ control }: { control: SeriesControl }) {
  const list = control.available.length > 0 ? control.available : control.selected
  const label = control.selected.length > 0 ? control.selected.join(', ') : 'Select segment'
  return (
    <Popover>
      <PopoverTrigger asChild>
        <WordButton aria-label={`Segment filter: ${label}`}>{label}</WordButton>
      </PopoverTrigger>
      <PopoverContent align="start" className="w-40 p-1.5">
        <div role="group" aria-label="Series" className="grid gap-0.5">
          {list.map((s) => {
            const on = control.selected.includes(s)
            return (
              <button
                key={s}
                type="button"
                aria-pressed={on}
                onClick={() => {
                  control.onToggle(s)
                }}
                className={cn(
                  'flex items-center justify-between rounded-md px-2 py-1.5 text-left text-sm hover:bg-muted',
                  on && 'bg-muted font-medium',
                )}
              >
                <span>{s}</span>
                {on && <span aria-hidden="true">✓</span>}
              </button>
            )
          })}
        </div>
      </PopoverContent>
    </Popover>
  )
}

function RowButtons({ ctx, path, name }: { ctx: Ctx; path: Path; name: string }) {
  const node = getAt(ctx.root, path)
  const steps = parsePath(path) ?? []
  const parentPath = steps.slice(0, -1).join('.')
  const index = steps[steps.length - 1] ?? 0
  const parent = path === '' ? undefined : getAt(ctx.root, parentPath)
  const siblings = parent?.type === 'group' ? parent.children.length : 0
  const note =
    node !== undefined && node.type !== 'group' && node.type !== 'compare' ? undefined : node?.note
  return (
    <>
      <NoteEditor
        name={name}
        note={note}
        onSave={(text) => {
          ctx.apply(setNote(ctx.root, path, text === '' ? null : text))
        }}
      />
      <Button
        type="button"
        variant="ghost"
        size="icon-sm"
        className="max-sm:size-10"
        aria-label={`Copy ${name}`}
        title={`Copy ${name}`}
        onClick={() => {
          if (node === undefined) return
          void copyNode(node).then(() => {
            ctx.say('Copied. Use Paste in any group.')
          })
        }}
      >
        <Copy aria-hidden />
      </Button>
      {path !== '' && (
        <>
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            className="max-sm:size-10"
            aria-label={`Duplicate ${name}`}
            title={`Duplicate ${name}`}
            onClick={() => {
              ctx.apply(duplicateAt(ctx.root, path), true)
            }}
          >
            <CopyPlus aria-hidden />
          </Button>
          <DragHandle
            name={name}
            canMoveUp={index > 0}
            canMoveDown={index < siblings - 1}
            onMove={(direction) => {
              ctx.apply(
                moveTo(ctx.root, path, parentPath, direction === 'up' ? index - 1 : index + 1),
              )
            }}
          />
          <Button
            type="button"
            variant="ghost"
            size="icon-sm"
            className="max-sm:size-10"
            aria-label={`Delete ${name}`}
            title={`Delete ${name}`}
            onClick={() => {
              const next = removeAt(ctx.root, path)
              if (next === ctx.root) ctx.say('A group needs at least one rule.')
              else ctx.apply(next)
            }}
          >
            <Trash2 aria-hidden />
          </Button>
        </>
      )}
    </>
  )
}

const RuleItem = memo(function RuleItem({ ctx, path, node }: { ctx: Ctx; path: Path; node: Node }) {
  const own = (node as { enabled?: boolean }).enabled !== false
  const label = path === '' ? 'Rule' : `Rule ${path}`
  return (
    <RuleRow
      switchName={`${label} on`}
      text={ctx.lines.get(path) ?? label}
      checked={own}
      effectivelyOn={ctx.on.get(path) ?? own}
      onCheckedChange={(checked) => {
        ctx.apply(setEnabled(ctx.root, path, checked))
      }}
      words={
        ctx.edit !== undefined && node.type === 'compare' ? (
          <RuleLine
            catalog={ctx.edit.catalog}
            path={path}
            node={node}
            stage={ctx.pending.get(path) ?? 'done'}
            onStageChange={(nextStage) => {
              ctx.setStage(path, nextStage)
            }}
            onChange={(p, changed) => {
              ctx.apply(replaceAt(ctx.root, p, changed))
            }}
          />
        ) : undefined
      }
      actions={
        ctx.edit !== undefined ? <RowButtons ctx={ctx} path={path} name={label} /> : undefined
      }
      problems={ctx.errorsByPath?.[path]}
      note={(node as { note?: string }).note}
      badge={
        <PassBadge
          counts={ctx.partCounts?.[path]}
          series={ctx.selectedSeries}
          outdated={ctx.outdated}
        />
      }
    />
  )
})

const GroupItem = memo(function GroupItem({
  ctx,
  path,
  node,
}: {
  ctx: Ctx
  path: Path
  node: GroupNode
}) {
  const title = ctx.titles.get(path) ?? 'Group'
  const own = node.enabled !== false
  const effective = ctx.on.get(path) ?? own
  const isRoot = path === ''
  const polarity = node.negate === true ? 'fails' : 'passes'
  const displayMode = normalizeGroupMode(node.mode)

  return (
    <section
      aria-label={title}
      className={cn(
        'grid gap-1.5 rounded-md border p-2',
        isRoot ? 'border-transparent p-0' : 'bg-muted/20',
      )}
    >
      <div className="flex flex-wrap items-center gap-x-1.5 gap-y-1 text-sm">
        {!isRoot && (
          <Switch
            size="sm"
            checked={own}
            aria-label={`${title} on`}
            onCheckedChange={(checked) => {
              ctx.apply(setEnabled(ctx.root, path, checked))
            }}
          />
        )}
        {isRoot ? (
          <>
            <h2 className="sr-only">{title}</h2>
            <span className="font-medium">Stock</span>
          </>
        ) : (
          <h2
            className={cn(
              'text-sm font-medium',
              !effective && 'text-muted-foreground line-through opacity-60',
            )}
          >
            {title}
          </h2>
        )}
        {!effective && <span className="text-muted-foreground">(off)</span>}

        {/* Dropdown 1: passes | fails */}
        <Select
          value={polarity}
          onValueChange={(value) => {
            ctx.apply(setGroupNegate(ctx.root, path, value === 'fails'))
          }}
        >
          <SelectTrigger size="sm" aria-label={`${title} polarity`} className="w-auto min-w-20">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            <SelectItem value="passes">passes</SelectItem>
            <SelectItem value="fails">fails</SelectItem>
          </SelectContent>
        </Select>

        {/* Dropdown 2: all | any 1 | any 2 | any 3 | any 4 | any 5 */}
        <Select
          value={displayMode}
          onValueChange={(mode) => {
            ctx.apply(setGroupMode(ctx.root, path, mode as GroupMode))
          }}
        >
          <SelectTrigger size="sm" aria-label={`${title} mode`} className="w-auto min-w-20">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {DISPLAY_GROUP_MODES.map((m) => (
              <SelectItem key={m} value={m}>
                {MODE_LABELS[m]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>

        {isRoot ? (
          <>
            <span>of the below filters</span>
            {ctx.seriesControl !== undefined && (
              <>
                <span>in</span>
                <SegmentSelector control={ctx.seriesControl} />
                <span>segment:</span>
              </>
            )}
          </>
        ) : (
          <span>of:</span>
        )}

        <PassBadge
          counts={ctx.partCounts?.[path]}
          series={ctx.selectedSeries}
          outdated={ctx.outdated}
        />
        {ctx.edit !== undefined && <RowButtons ctx={ctx} path={path} name={title} />}
      </div>
      {ctx.errorsByPath?.[path]?.map((message, i) => (
        <p
          key={`${String(i)} ${message}`}
          role="alert"
          className="text-sm text-red-700 dark:text-red-300"
        >
          Problem: {message}
        </p>
      ))}
      {node.note !== undefined && node.note !== '' && (
        <p className="text-xs italic text-muted-foreground">Note: {node.note}</p>
      )}
      <div className={cn('grid gap-1', !isRoot && 'pl-3')}>
        {node.children.map((child, i) => (
          <Part key={childPath(path, i)} ctx={ctx} path={childPath(path, i)} node={child} />
        ))}
        {ctx.edit !== undefined && (
          <div className="flex flex-wrap items-center gap-2 py-1">
            <AddMenu
              groupPath={path}
              title={title}
              catalog={ctx.edit.catalog}
              saved={ctx.edit.saved}
              onAdd={(added) => {
                if (added.type === 'compare') {
                  ctx.setStage(childPath(path, node.children.length), 'op')
                }
                ctx.apply(insertAt(ctx.root, path, node.children.length, added), true)
              }}
            />
            <Button
              type="button"
              variant="outline"
              size="sm"
              aria-label={`Paste into ${title}`}
              disabled={ctx.pasting}
              onClick={() => {
                ctx.paste(path)
              }}
            >
              <ClipboardPaste aria-hidden />
              Paste
            </Button>
          </div>
        )}
      </div>
    </section>
  )
})

function Part({ ctx, path, node }: { ctx: Ctx; path: Path; node: Node }) {
  if (node.type === 'group') return <GroupItem ctx={ctx} path={path} node={node} />
  if (node.type === 'compare') return <RuleItem ctx={ctx} path={path} node={node} />
  return null
}

function useSameContent<T>(value: T): T {
  const [kept, setKept] = useState(value)
  if (kept !== value && JSON.stringify(kept) !== JSON.stringify(value)) setKept(value)
  return kept
}

/** The condition tree as nested groups and rules with 2-part headers and root segment filter. */
export function GroupView({
  tree,
  onChange,
  rootErrors,
  errorsByPath,
  selectedSeries,
  seriesControl,
  lines,
  partCounts,
  outdated,
  edit,
}: GroupViewProps) {
  const on = useMemo(() => effectiveOnMap(tree), [tree])
  const titles = useMemo(() => groupTitles(tree), [tree])
  const [notice, setNotice] = useState<string | null>(null)
  const [pasting, setPasting] = useState(false)
  const [pending, setPending] = useState<ReadonlyMap<Path, RuleStage>>(() => new Map())
  const setStage = useCallback((path: Path, stage: RuleStage) => {
    setPending((prev) => {
      const next = new Map(prev)
      if (stage === 'done') next.delete(path)
      else next.set(path, stage)
      return next
    })
  }, [])
  const stableErrors = useSameContent(errorsByPath)
  const stableSeries = useSameContent(selectedSeries)
  const latest = useRef({ tree, onChange })
  useEffect(() => {
    latest.current = { tree, onChange }
  })
  const mounted = useRef(true)
  useEffect(() => {
    mounted.current = true
    return () => {
      mounted.current = false
    }
  }, [])
  const busy = useRef(false)
  const apply = useCallback(
    (next: Node, adding = false) => {
      if (next === tree) return
      if (countParts(next) > MAX_PARTS) {
        setNotice(
          adding
            ? `A scan can have at most ${String(MAX_PARTS)} parts, so that was not added.`
            : `A scan can have at most ${String(MAX_PARTS)} parts.`,
        )
        return
      }
      setNotice(null)
      latest.current.onChange(next)
    },
    [tree],
  )
  const paste = useCallback((path: Path) => {
    if (busy.current) return
    busy.current = true
    setPasting(true)
    void pasteNode().then((result) => {
      busy.current = false
      if (!mounted.current) return
      setPasting(false)
      if (!result.ok) {
        setNotice(result.message)
        return
      }
      const now = latest.current.tree
      const group = getAt(now, path)
      if (group?.type !== 'group') {
        setNotice('That group is no longer there.')
        return
      }
      const next = insertAt(now, path, group.children.length, result.node)
      if (countParts(next) > MAX_PARTS) {
        setNotice(`A scan can have at most ${String(MAX_PARTS)} parts, so that was not added.`)
        return
      }
      setNotice(null)
      latest.current.onChange(next)
    })
  }, [])
  const ctx: Ctx = useMemo(
    () => ({
      lines,
      partCounts,
      outdated,
      edit,
      errorsByPath: stableErrors,
      selectedSeries: stableSeries,
      seriesControl,
      root: tree,
      on,
      titles,
      apply,
      say: setNotice,
      paste,
      pasting,
      pending,
      setStage,
    }),
    [
      lines,
      partCounts,
      outdated,
      edit,
      stableErrors,
      stableSeries,
      seriesControl,
      tree,
      on,
      titles,
      apply,
      paste,
      pasting,
      pending,
      setStage,
    ],
  )
  return (
    <div className="grid gap-1">
      {rootErrors?.map((message, i) => (
        <p
          key={`${String(i)} ${message}`}
          role="alert"
          className="text-sm font-medium text-red-700 dark:text-red-300"
        >
          Problem: {message}
        </p>
      ))}
      <Part ctx={ctx} path="" node={tree} />
      <p role="status" className="text-sm text-muted-foreground">
        {notice}
      </p>
    </div>
  )
}
