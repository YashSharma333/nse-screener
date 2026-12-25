import { Link } from 'react-router-dom'
import { useEffect, useRef, useState, type KeyboardEvent } from 'react'
import {
  Sheet,
  SheetContent,
  SheetDescription,
  SheetHeader,
  SheetTitle,
} from '@/components/ui/sheet'
import { escapeAttr } from '@/lib/dom'
import type { Node } from '@/model/tree'
import { StockBody } from './StockBody'
import type { TradeOverlay } from './PriceChart'

export interface StockDrawerProps {
  /** The symbol shown; null keeps the drawer closed. */
  symbol: string | null
  /** The scan's rules, for "Why it matched". */
  condition: Node | null
  /** The results table's symbols in display order; ArrowUp and ArrowDown walk this list. */
  symbols: string[]
  onSymbolChange: (symbol: string) => void
  onClose: () => void
  /** What the arrow keys walk, in words: "results" (the table) or "list" (the watchlist). */
  listName?: string
  /** Another symbol to focus on close when the shown one has no row any more (e.g. it was unstarred). */
  fallbackFocus?: (shown: string) => string | null
  /** Optional backtest trade price lines (entry, initial stop, partial exit, exit). */
  tradeOverlay?: TradeOverlay | null
}

/** A symbol reached by arrow keys is fetched only after the keys rest this long. */
const STEP_PAUSE_MS = 150

/** Side sheet for one stock: a dialog with a focus trap; Escape closes and focus goes back to the row. */
export function StockDrawer({
  symbol,
  condition,
  symbols,
  onSymbolChange,
  onClose,
  listName = 'results',
  fallbackFocus,
  tradeOverlay = null,
}: StockDrawerProps) {
  // The close handler runs after `symbol` is already null, so remember the last open one.
  const lastSymbol = useRef<string | null>(null)
  useEffect(() => {
    if (symbol !== null) lastSymbol.current = symbol
  }, [symbol])
  // The title follows the keys at once; the body (and its requests) follows after a pause, so
  // stepping quickly through ten stocks asks for one. Opening and closing are not delayed.
  const [bodySymbol, setBodySymbol] = useState(symbol)
  if ((symbol === null || bodySymbol === null) && bodySymbol !== symbol) setBodySymbol(symbol)
  useEffect(() => {
    if (symbol === null || bodySymbol === null || symbol === bodySymbol) return
    const timer = setTimeout(() => {
      setBodySymbol(symbol)
    }, STEP_PAUSE_MS)
    return () => {
      clearTimeout(timer)
    }
  }, [symbol, bodySymbol])
  function onKeyDown(e: KeyboardEvent) {
    if (symbol === null || (e.key !== 'ArrowDown' && e.key !== 'ArrowUp')) return
    const at = symbols.indexOf(symbol)
    const next = symbols[at + (e.key === 'ArrowDown' ? 1 : -1)]
    // Only a real move takes the key; otherwise the arrows scroll the sheet. Text fields keep theirs.
    const target = e.target
    if (target instanceof HTMLElement && /^(INPUT|SELECT|TEXTAREA)$/.test(target.tagName)) return
    if (at === -1 || next === undefined) return
    e.preventDefault()
    // A held key repeats fast: take the first press only.
    if (!e.repeat) onSymbolChange(next)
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
          const find = (name: string) =>
            document.querySelector<HTMLElement>(`button[data-symbol="${escapeAttr(name)}"]`)
          const other = fallbackFocus?.(shown)
          const row = find(shown) ?? (other == null ? null : find(other))
          if (row !== null) {
            e.preventDefault()
            row.focus()
          }
        }}
      >
        <SheetHeader>
          <SheetTitle>{symbol ?? 'Stock'}</SheetTitle>
          <SheetDescription>
            {`Chart, rules and key facts. Use the up and down arrow keys to step through the ${listName}.`}
          </SheetDescription>
          {symbol !== null && (
            <Link to={`/stock/${encodeURIComponent(symbol)}`} className="w-fit text-sm underline">
              Open full page
            </Link>
          )}
        </SheetHeader>
        <div className="px-4 pb-4">
          {bodySymbol !== null && (
            <div className={bodySymbol === symbol ? undefined : 'opacity-60'}>
              <StockBody symbol={bodySymbol} condition={condition} tradeOverlay={tradeOverlay} />
            </div>
          )}
        </div>
      </SheetContent>
    </Sheet>
  )
}
