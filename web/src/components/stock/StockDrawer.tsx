import { Link } from 'react-router-dom'
import { useEffect, useRef, type KeyboardEvent } from 'react'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import type { Node } from '@/model/tree'
import { StockBody } from './StockBody'

// A symbol is checked text (letters, digits, & _ -), but quote it safely anyway; jsdom has no CSS.escape.
function escapeAttr(text: string): string {
  return typeof CSS === 'undefined' ? text.replace(/["\\]/g, '\\$&') : CSS.escape(text)
}

export interface StockDrawerProps {
  /** The symbol shown; null keeps the drawer closed. */
  symbol: string | null
  /** The scan's rules, for "Why it matched". */
  condition: Node | null
  /** The results table's symbols in display order; ArrowUp and ArrowDown walk this list. */
  symbols: string[]
  onSymbolChange: (symbol: string) => void
  onClose: () => void
}

/** Side sheet for one stock: a dialog with a focus trap; Escape closes and focus goes back to the row. */
export function StockDrawer({
  symbol,
  condition,
  symbols,
  onSymbolChange,
  onClose,
}: StockDrawerProps) {
  // The close handler runs after `symbol` is already null, so remember the last open one.
  const lastSymbol = useRef<string | null>(null)
  useEffect(() => {
    if (symbol !== null) lastSymbol.current = symbol
  }, [symbol])
  function onKeyDown(e: KeyboardEvent) {
    if (symbol === null || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return
    const at = symbols.indexOf(symbol)
    const next = symbols[at + (e.key === 'ArrowDown' ? 1 : -1)]
    // Only a real move takes the key; otherwise the arrows scroll the sheet. Text fields keep theirs.
    const target = e.target
    if (target instanceof HTMLElement && /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName)) return
    if (at === -1 || next === undefined) return
    e.preventDefault()
    onSymbolChange(next)
  }
  return (
    <Sheet
      open={symbol !== null}
      onOpenChange={(open) => {
        if (!open) onClose()
      }}
    >
      <SheetContent
        className="w-full overflow-y-auto motion-reduce:animate-none motion-reduce:transition-none sm:max-w-xl data-[side=right]:w-full"
        onKeyDown={onKeyDown}
        onCloseAutoFocus={(e) => {
          // Back to the row's symbol button, which may differ from the one that opened the drawer.
          const shown = lastSymbol.current
          if (shown === null) return
          const row = document.querySelector<HTMLElement>(
            `button[data-symbol="${escapeAttr(shown)}"]`,
          )
          if (row !== null) {
            e.preventDefault()
            row.focus()
          }
        }}
      >
        <SheetHeader>
          <SheetTitle>{symbol ?? 'Stock'}</SheetTitle>
          <SheetDescription>
            {
              'Chart, rules and key facts. Use the up and down arrow keys to move through the results.'
            }
          </SheetDescription>
          {symbol !== null && (
            <Link to={`/stock/${encodeURIComponent(symbol)}`} className="w-fit text-sm underline">
              Open full page
            </Link>
          )}
        </SheetHeader>
        <div className="px-4 pb-4">
          {symbol !== null && <StockBody symbol={symbol} condition={condition} />}
        </div>
      </SheetContent>
    </Sheet>
  )
}
