import { render, screen, waitFor } from '@testing-library/react'
import { vi } from 'vitest'
import type { BacktestEquityResponse } from '@/api/types'
import { EquityChart } from './EquityChart'

const charts = vi.hoisted(() => {
  const setData = vi.fn()
  const remove = vi.fn()
  const createChart = vi.fn(() => ({
    addSeries: vi.fn(() => ({ setData })),
    applyOptions: vi.fn(),
    timeScale: () => ({ fitContent: vi.fn() }),
    remove,
  }))
  return { setData, remove, createChart }
})
vi.mock('lightweight-charts', () => ({ createChart: charts.createChart, LineSeries: {} }))

const data: BacktestEquityResponse = {
  dates: ['2026-01-01', '2026-01-02', '2026-01-05'],
  equity: [500000, 510000, 495000],
  cash: [500000, 400000, 495000],
  open_positions: [0, 1, 0],
}

describe('EquityChart', () => {
  beforeEach(() => vi.clearAllMocks())

  it('draws the equity line from the API points and removes the chart on unmount', async () => {
    const { unmount } = render(<EquityChart data={data} />)
    await waitFor(() => {
      expect(charts.setData).toHaveBeenCalled()
    })
    expect(charts.setData).toHaveBeenLastCalledWith([
      { time: '2026-01-01', value: 500000 },
      { time: '2026-01-02', value: 510000 },
      { time: '2026-01-05', value: 495000 },
    ])
    expect(charts.createChart).toHaveBeenCalledTimes(1)
    unmount()
    expect(charts.remove).toHaveBeenCalled()
  })

  it('describes the curve in words for a screen reader', () => {
    render(<EquityChart data={data} />)
    expect(screen.getByRole('img', { name: 'Equity curve' })).toBeInTheDocument()
    expect(screen.getByText(/3 days from Thu 1 Jan 2026 to Mon 5 Jan 2026/)).toBeInTheDocument()
    expect(screen.getByText(/lowest 4,95,000/)).toBeInTheDocument()
    expect(screen.getByText(/highest 5,10,000/)).toBeInTheDocument()
  })

  it('says so when there are no days', () => {
    render(<EquityChart data={{ dates: [], equity: [], cash: [], open_positions: [] }} />)
    expect(screen.getByText('No equity points.')).toBeInTheDocument()
  })
})
