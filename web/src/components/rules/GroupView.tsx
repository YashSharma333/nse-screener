import { useMemo } from 'react'
import { PassBadge } from './PassBadge'
import { RuleRow } from './RuleRow'
import {
  Select,
  SelectContent,
  SelectItem,
  SelectTrigger,
  SelectValue,
} from '@/components/ui/select'
import { Switch } from '@/components/ui/switch'
import { cn } from '@/lib/utils'
import { setEnabled, setGroupMode } from '@/model/edit'
import { childPath, effectiveOnMap, type Path } from '@/model/paths'
import { GROUP_MODES, type GroupMode, type GroupNode, type Node } from '@/model/tree'

/** What each group mode means, from the backend (src/conditions/nodes.py). */
export const MODE_LABELS: Record<GroupMode, string> = {
  all: 'All of these',
  any: 'At least 1 of these',
  any_1: 'Exactly 1 of these',
  any_2: 'At least 2 of these',
}

export interface GroupViewProps {
  tree: Node
  onChange: (next: Node) => void
  /** Plain-English text per path (from the API); a path without text shows "Rule <path>". */
  lines: ReadonlyMap<Path, string>
  /** `part_counts` of the last run; undefined before the first run. */
  partCounts: Record<string, Record<string, number>> | undefined
  selectedSeries: string[]
  /** The tree was edited after the run the counts belong to. */
  outdated: boolean
}

interface Ctx extends Omit<GroupViewProps, 'tree'> {
  root: Node
  on: ReadonlyMap<Path, boolean>
  titles: ReadonlyMap<Path, string>
}

/** "Group 1", "Group 1.1": numbers follow the group nodes in tree order; a label replaces the number. */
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

function RuleItem({ ctx, path, node }: { ctx: Ctx; path: Path; node: Node }) {
  const own = (node as { enabled?: boolean }).enabled !== false
  const label = path === '' ? 'Rule' : `Rule ${path}`
  return (
    <RuleRow
      switchName={`${label} on`}
      text={ctx.lines.get(path) ?? label}
      checked={own}
      effectivelyOn={ctx.on.get(path) ?? own}
      onCheckedChange={(checked) => {
        ctx.onChange(setEnabled(ctx.root, path, checked))
      }}
      badge={
        <PassBadge
          counts={ctx.partCounts?.[path]}
          series={ctx.selectedSeries}
          outdated={ctx.outdated}
        />
      }
    />
  )
}

function GroupItem({ ctx, path, node }: { ctx: Ctx; path: Path; node: GroupNode }) {
  const title = ctx.titles.get(path) ?? 'Group'
  const own = node.enabled !== false
  const effective = ctx.on.get(path) ?? own
  return (
    <section
      aria-label={title}
      className={cn(
        'grid gap-1 rounded-md border p-2',
        path === '' ? 'border-transparent p-0' : 'bg-muted/20',
      )}
    >
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        {path !== '' && (
          <Switch
            size="sm"
            checked={own}
            aria-label={`${title} on`}
            onCheckedChange={(checked) => {
              ctx.onChange(setEnabled(ctx.root, path, checked))
            }}
          />
        )}
        <h2
          className={cn(
            'text-sm font-medium',
            !effective && 'text-muted-foreground line-through opacity-60',
          )}
        >
          {title}
        </h2>
        {!effective && <span className="text-sm text-muted-foreground">(off)</span>}
        <Select
          value={node.mode}
          onValueChange={(mode) => {
            ctx.onChange(setGroupMode(ctx.root, path, mode as GroupMode))
          }}
        >
          <SelectTrigger size="sm" aria-label={`${title} mode`} className="w-auto min-w-44">
            <SelectValue />
          </SelectTrigger>
          <SelectContent>
            {GROUP_MODES.map((m) => (
              <SelectItem key={m} value={m}>
                {MODE_LABELS[m]}
              </SelectItem>
            ))}
          </SelectContent>
        </Select>
        <PassBadge
          counts={ctx.partCounts?.[path]}
          series={ctx.selectedSeries}
          outdated={ctx.outdated}
        />
      </div>
      <div className={cn('grid gap-1', path !== '' && 'pl-3')}>
        {node.children.map((child, i) => (
          <Part key={childPath(path, i)} ctx={ctx} path={childPath(path, i)} node={child} />
        ))}
      </div>
    </section>
  )
}

function Part({ ctx, path, node }: { ctx: Ctx; path: Path; node: Node }) {
  if (node.type === 'group') return <GroupItem ctx={ctx} path={path} node={node} />
  if (node.type === 'compare') return <RuleItem ctx={ctx} path={path} node={node} />
  return null
}

/** The condition tree as numbered groups and rules, each with an on/off switch and a pass badge. */
export function GroupView({ tree, ...rest }: GroupViewProps) {
  const on = useMemo(() => effectiveOnMap(tree), [tree])
  const titles = useMemo(() => groupTitles(tree), [tree])
  const ctx: Ctx = { ...rest, root: tree, on, titles }
  return (
    <div className="grid gap-1">
      <Part ctx={ctx} path="" node={tree} />
    </div>
  )
}
