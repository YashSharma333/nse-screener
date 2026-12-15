import type { ExplainResponse } from '@/api/types'
import { formatPlainNumber } from '@/format/money'
import { cn } from '@/lib/utils'

type Line = ExplainResponse['lines'][number]

function depth(path: string): number {
  return path === '' ? 0 : path.split('.').length
}

/** A line is a group when another line sits under its path. */
function isGroup(line: Line, lines: Line[]): boolean {
  const prefix = line.path === '' ? '' : `${line.path}.`
  return lines.some(
    (o) => o !== line && o.path !== '' && (line.path === '' || o.path.startsWith(prefix)),
  )
}

/** The rule lines of the scan judged on this stock, grouped by the group paths; passed/failed/off are words and marks, never colour alone. */
export function WhyItMatched({ lines }: { lines: Line[] }) {
  return (
    <section aria-labelledby="why-matched" className="grid gap-2">
      <h3 id="why-matched" className="text-sm font-medium">
        Why it matched
      </h3>
      <ul className="grid gap-1 text-sm">
        {lines.map((line) => {
          const off = line.passed === null
          const group = isGroup(line, lines)
          return (
            <li
              key={line.path === '' ? 'root' : line.path}
              style={{ paddingLeft: `${String(depth(line.path) * 1)}rem` }}
              className={cn(
                'flex flex-wrap items-baseline gap-x-2',
                off && 'text-muted-foreground',
              )}
            >
              <span aria-hidden="true">{off ? '–' : line.passed ? '✓' : '✗'}</span>
              <span className="sr-only">
                {off ? 'Off:' : line.passed ? 'Passed:' : 'Did not pass:'}
              </span>
              <span className={cn(group && 'font-medium')}>{line.text}</span>
              {off ? (
                <span className="text-xs">off</span>
              ) : (
                !group &&
                (line.left !== null || line.right !== null) && (
                  <span className="text-xs text-muted-foreground tabular-nums">
                    {`left ${formatPlainNumber(line.left)}, right ${formatPlainNumber(line.right)}`}
                  </span>
                )
              )}
            </li>
          )
        })}
      </ul>
    </section>
  )
}
