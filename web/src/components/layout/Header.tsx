import { DataBadge } from './DataBadge'
import { ThemeSwitch } from './ThemeSwitch'

export function Header() {
  return (
    <header className="flex items-center justify-between gap-3 border-b px-4 py-2">
      <span className="font-semibold">NSE Screener</span>
      <DataBadge />
      <ThemeSwitch />
    </header>
  )
}
