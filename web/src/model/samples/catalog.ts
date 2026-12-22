import type { CatalogResponse } from '@/api/types'

/** A small catalog shaped like GET /api/catalog, for tests only. */
export function sampleCatalog(): CatalogResponse {
  const length = (def: number) => ({ name: 'length', type: "<class 'int'>", default: def })
  const source = { name: 'source', type: "<class 'str'>", default: 'close' }
  return {
    compare_ops: ['>', '>=', '<', '<=', '=', '!=', 'crossed_above', 'crossed_below'],
    fields: ['open', 'high', 'low', 'close', 'volume', 'market_cap', 'rs_rating'],
    functions: ['abs', 'sqrt', 'log', 'log10', 'floor', 'ceil', 'round', 'square'],
    group_modes: ['all', 'any_1', 'any_2', 'any_3', 'any_4', 'any_5', 'any'],
    index_fields: ['open', 'high', 'low', 'close'],
    indexes: ['NIFTY 500', 'NIFTY 50'],
    math_ops: ['+', '-', '*', '/'],
    window_stats: ['max', 'min', 'sum', 'count', 'mean'],
    indicators: [
      {
        name: 'sma',
        summary: 'Simple Moving Average',
        outputs: [],
        parameters: [length(20), source],
      },
      {
        name: 'ema',
        summary: 'Exponential Moving Average',
        outputs: [],
        parameters: [length(20), source],
      },
      {
        name: 'rsi',
        summary: 'Relative Strength Index',
        outputs: [],
        parameters: [length(14), source],
      },
      {
        name: 'macd',
        summary: 'Moving Average Convergence Divergence',
        outputs: ['line', 'signal', 'histogram'],
        parameters: [
          { name: 'fast', type: "<class 'int'>", default: 12 },
          { name: 'slow', type: "<class 'int'>", default: 26 },
          { name: 'signal', type: "<class 'int'>", default: 9 },
          source,
          { name: 'output', type: "<class 'str'>", default: 'line' },
        ],
      },
      {
        name: 'atr',
        summary: 'Average True Range',
        outputs: ['value', 'percent'],
        parameters: [length(14), { name: 'output', type: "<class 'str'>", default: 'value' }],
      },
    ],
  }
}
