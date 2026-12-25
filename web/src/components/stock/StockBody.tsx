import { useState } from 'react'
import { ApiError } from '@/api/errors'
import { isValidSymbol, useExplain, useStock } from '@/api/useStock'
import { Button } from '@/components/ui/button'
import { formatPrice } from '@/format/money'
import { formatChange } from '@/format/percent'
import { useWatchlist } from '@/store/watchlist'
import type { Node } from '@/model/tree'
import { cn } from '@/lib/utils'
import { Facts } from './Facts'
import { PriceChart, type TradeOverlay } from './PriceChart'
import { RangeButtons } from './RangeButtons'
import { WhyItMatched } from './WhyItMatched'

export const DEFAULT_DAYS = 250

const TONE = {
  up: 'text-emerald-700 dark:text-emerald-400',
  down: 'text-red-700 dark:text-red-400',
  flat: 'text-muted-foreground',
  none: 'text-muted-foreground',
} as const

/** Everything under the stock's title, shared by the drawer and the page. `condition` is the last scan's rules (null: no Why section). */
export function StockBody({
  symbol,
  condition,
  explainEnabled = true,
  tradeOverlay = null,
}: {
  symbol: string
  condition: Node | null
  explainEnabled?: boolean
  tradeOverlay?: TradeOverlay | null
}) {
  const [days, setDays] = useState(DEFAULT_DAYS)
  const stock = useStock(symbol, days)
  const explain = useExplain(symbol, condition, explainEnabled)
  const watchlist = useWatchlist()

  if (!isValidSymbol(symbol)) {
    return <p className="text-sm">{`We have no data for ${symbol}.`}</p>
  }
  if (stock.isError) {
    const notFound = stock.error instanceof ApiError && stock.error.status === 404
    return (
      <div className="grid gap-2 text-sm" role="alert">
        <p>
          {notFound
            ? `We have no data for ${symbol}.`
            : stock.error instanceof ApiError
              ? stock.error.message
              : 'Something went wrong. Try again.'}
        </p>
        {!notFound && (
          <Button
            variant="outline"
            className="w-fit"
            onClick={() => {
              void stock.refetch()
            }}
          >
            Try again
          </Button>
        )}
      </div>
    )
  }
  // Keep the last chart on screen while another range loads.
  const data = stock.data
  if (data === undefined) {
    return (
      <p role="status" className="text-sm text-muted-foreground">
        Loading {symbol}…
      </p>
    )
  }

  const closeValue = data.bars[data.bars.length - 1]?.close ?? null
  const change = formatChange(data.facts.change_1d)
  const starred = watchlist.has(symbol)
  return (
    <div className="grid gap-4">
      <div className="flex flex-wrap items-center gap-x-3 gap-y-1">
        <span className="text-xs text-muted-foreground">{`Series ${data.series}`}</span>
        <span className="text-lg font-semibold tabular-nums">{formatPrice(closeValue)}</span>
        <span className={cn('text-sm tabular-nums', TONE[change.tone])}>{change.text}</span>
        <Button
          type="button"
          variant="outline"
          size="sm"
          aria-pressed={starred}
          onClick={() => {
            watchlist.toggle(symbol)
          }}
        >
          <span aria-hidden="true">{starred ? '★' : '☆'}</span>
          {starred ? 'On watchlist' : 'Add to watchlist'}
        </Button>
      </div>
      {watchlist.problem !== null && (
        <p role="status" className="text-sm">
          {watchlist.problem}
        </p>
      )}
      <RangeButtons days={days} onChange={setDays} />
      <PriceChart stock={data} busy={stock.isPlaceholderData} tradeOverlay={tradeOverlay} />
      {condition !== null && explainEnabled && (
        <>
          {explain.isPending && (
            <p role="status" className="text-sm text-muted-foreground">
              Checking the rules…
            </p>
          )}
          {explain.isError && (
            <div role="alert" className="grid gap-2 text-sm">
              <p>
                {explain.error instanceof ApiError && explain.error.status === 422
                  ? explain.error.message
                  : 'We could not check the rules for this stock.'}
              </p>
              <Button
                variant="outline"
                size="sm"
                className="w-fit"
                onClick={() => {
                  void explain.refetch()
                }}
              >
                Try again
              </Button>
            </div>
          )}
          {explain.data && <WhyItMatched lines={explain.data.lines} />}
        </>
      )}
      <Facts facts={data.facts} />
    </div>
  )
}
