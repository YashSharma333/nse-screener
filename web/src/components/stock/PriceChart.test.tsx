import { render, screen } from '@testing-library/react'
import { vi } from 'vitest'
import type { StockResponse } from '@/api/types'
import { PriceChart } from './PriceChart'

// The dynamic import of the chart library rejects (a blocked or failed chunk download).
vi.mock('lightweight-charts', () => {
  throw new Error('chunk failed')
})

const stock: StockResponse = {
  symbol: 'AAA',
  series: 'EQ',
  bars: [{ date: '2026-02-01', open: 1, high: 2, low: 1, close: 2, volume: 5 }],
  indicators: { sma_50: [null], sma_200: [null], ema_20: [null] },
  facts: {
    avg_volume_20: 1,
    change_1d: 1,
    high_52w: 3,
    low_52w: 1,
    market_cap_crore: 5,
    rsi_14: 50,
  },
}

describe('PriceChart when the chart library cannot load', () => {
  it('says so in an alert and keeps the text summary', async () => {
    render(<PriceChart stock={stock} />)
    expect(await screen.findByRole('alert')).toHaveTextContent(
      'Chart could not load. Reload the page.',
    )
    expect(screen.getByText(/AAA, 1 days from 2026-02-01/)).toBeInTheDocument()
  })

  it('shows the trade overlay legend strip when tradeOverlay is provided', async () => {
    render(
      <PriceChart
        stock={stock}
        tradeOverlay={{
          entryPrice: 100,
          entryDate: '2026-02-01',
          exitPrice: 120,
          exitDate: '2026-02-10',
          exitReason: 'target_hit',
          initialStop: 95,
          partialExitPrice: 110,
          partialExitDate: '2026-02-05',
        }}
      />,
    )
    expect(await screen.findByLabelText('Trade price levels')).toBeInTheDocument()
    expect(screen.getByText(/Entry 100 \(2026-02-01\)/)).toBeInTheDocument()
    expect(screen.getByText(/Initial SL 95/)).toBeInTheDocument()
    expect(screen.getByText(/Partial 110 \(2026-02-05\)/)).toBeInTheDocument()
    expect(screen.getByText(/Exit 120 \(2026-02-10\) · target hit/)).toBeInTheDocument()
  })
})
