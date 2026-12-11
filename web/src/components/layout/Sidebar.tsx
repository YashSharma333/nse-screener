import { Bookmark, ListFilter } from 'lucide-react'
import { NavLink } from 'react-router-dom'
import { cn } from '@/lib/utils'

const LINKS = [
  { to: '/', label: 'Scans', icon: ListFilter, end: true },
  { to: '/watchlist', label: 'Watchlist', icon: Bookmark, end: false },
]

/** Bottom bar below the md breakpoint, left column from md up. */
export function Sidebar() {
  return (
    <nav
      aria-label="Main"
      className="fixed inset-x-0 bottom-0 z-10 border-t bg-background md:static md:w-44 md:shrink-0 md:border-t-0 md:border-r"
    >
      <ul className="flex justify-around md:flex-col md:justify-start md:gap-1 md:p-2">
        {LINKS.map(({ to, label, icon: Icon, end }) => (
          <li key={to} className="flex-1 md:flex-none">
            <NavLink
              to={to}
              end={end}
              className={({ isActive }) =>
                cn(
                  'flex items-center justify-center gap-2 rounded-md px-3 py-3 text-sm md:justify-start md:py-2',
                  isActive
                    ? 'bg-accent font-medium text-accent-foreground'
                    : 'text-muted-foreground hover:bg-accent/50',
                )
              }
            >
              <Icon className="size-4" aria-hidden="true" />
              {label}
            </NavLink>
          </li>
        ))}
      </ul>
    </nav>
  )
}
