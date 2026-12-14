import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { IndicatorParams } from './IndicatorParams'
import type { CatalogResponse } from '@/api/types'
import type { IndicatorNode } from '@/model/tree'

const real = Object.values(
  import.meta.glob<CatalogResponse>('../../../e2e/fixtures/catalog.json', {
    eager: true,
    import: 'default',
  }),
)[0] as CatalogResponse

function setup(node: IndicatorNode) {
  const onChange = vi.fn()
  render(<IndicatorParams catalog={real} node={node} side="Left" onChange={onChange} />)
  return { onChange, user: userEvent.setup() }
}

describe('IndicatorParams', () => {
  it('shows the engine default source (Close) when the node has none', async () => {
    const { user } = setup({ type: 'indicator', name: 'sma', params: { length: 20 } })
    const word = screen.getByRole('button', { name: 'Left SMA source: Close' })
    await user.click(word)
    expect(screen.getByRole('menuitemradio', { name: /Close/ })).toBeChecked()
  })
  it('shows a source that is not a field as read-only text', () => {
    setup({
      type: 'indicator',
      name: 'sma',
      params: { length: 20 },
      source: { type: 'indicator', name: 'rsi', params: { length: 14 } },
    })
    expect(screen.getByText('RSI(Close, 14)')).toBeInTheDocument()
    expect(screen.queryByRole('button', { name: /source/ })).not.toBeInTheDocument()
  })
  it('keeps a parameter with an odd value visible as text', () => {
    setup({
      type: 'indicator',
      name: 'sma',
      params: { length: null as unknown as number },
    })
    expect(screen.getByText('length: not set')).toBeInTheDocument()
  })
  it('keeps matching params and the source when the indicator changes', async () => {
    const { onChange, user } = setup({
      type: 'indicator',
      name: 'sma',
      params: { length: 50 },
      source: { type: 'field', name: 'high' },
      days_ago: 2,
    })
    await user.click(screen.getByRole('button', { name: 'Left indicator: SMA' }))
    await user.click(screen.getByRole('menuitemradio', { name: 'EMA' }))
    expect(onChange).toHaveBeenCalledWith({
      type: 'indicator',
      name: 'ema',
      params: { length: 50 },
      source: { type: 'field', name: 'high' },
      days_ago: 2,
    })
  })
  it('drops what the new indicator does not have and resets what changed type', async () => {
    const { onChange, user } = setup({ type: 'indicator', name: 'sma', params: { length: 50 } })
    await user.click(screen.getByRole('button', { name: 'Left indicator: SMA' }))
    await user.click(screen.getByRole('menuitemradio', { name: 'TRUE_RANGE' }))
    expect(onChange).toHaveBeenCalledWith({ type: 'indicator', name: 'true_range', params: {} })
  })
  it('keeps days_ago of a field source when the source changes', async () => {
    const { onChange, user } = setup({
      type: 'indicator',
      name: 'sma',
      params: { length: 20 },
      source: { type: 'field', name: 'high', days_ago: 2 },
    })
    await user.click(screen.getByRole('button', { name: 'Left SMA source: High' }))
    await user.click(screen.getByRole('menuitemradio', { name: 'Low' }))
    expect((onChange.mock.calls[0]?.[0] as IndicatorNode).source).toEqual({
      type: 'field',
      name: 'low',
      days_ago: 2,
    })
  })
})
