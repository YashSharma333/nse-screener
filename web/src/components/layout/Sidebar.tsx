import { Bookmark, ListFilter, TrendingUp } from 'lucide-react'
import { Link, useLocation } from 'react-router-dom'
import { cn } from '@/lib/utils'

/** `prefixes` are extra path starts that also count as this link (the screener lives under /scan/). */
const LINKS = [
  { to: '/', label: 'Scans', icon: ListFilter, end: true, prefixes: ['/scan/'] },
  { to: '/watchlist', label: 'Watchlist', icon: Bookmark, end: false, prefixes: [] as string[] },
  { to: '/backtests', label: 'Backtests', icon: TrendingUp, end: false, prefixes: [] as string[] },
]

/** Bottom bar below the md breakpoint, left column from md up. */
export function Sidebar() {
  const { pathname } = useLocation()
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 border-t bg-background md:static md:w-44 md:shrink-0 md:border-t-0 md:border-r"
    >
      <ul className="flex justify-around md:flex-col md:justify-start md:gap-1 md:p-2">
        {LINKS.map(({ to, label, icon: Icon, end, prefixes }) => {
          const isActive =
            (end ? pathname === to : pathname === to || pathname.startsWith(`${to}/`)) ||
            prefixes.some((p) => pathname.startsWith(p))
          return (
            <li key={to} className="flex-1 md:flex-none">
              <Link
                to={to}
                aria-current={isActive ? 'page' : undefined}
                className={cn(
                  'flex items-center justify-center gap-2 rounded-md px-3 py-3 text-sm md:justify-start md:py-2',
                  isActive
                    ? 'bg-accent font-medium text-accent-foreground'
                    : 'text-muted-foreground hover:bg-accent/50',
                )}
              >
                <Icon className="size-4" aria-hidden="true" />
                {label}
              </Link>
            </li>
          )
        })}
      </ul>
    </nav>
  )
}
