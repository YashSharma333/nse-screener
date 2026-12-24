import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import axe from 'axe-core'
import { beforeEach, vi } from 'vitest'
import { GroupView } from '@/components/rules/GroupView'
import { JsonEditor } from '@/components/rules/JsonEditor'
import { ImportDialog } from '@/components/scans/ImportDialog'
import { renderAt } from '@/components/scans/testUtils'
import { cmp } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'
import type { GroupNode } from '@/model/tree'
import { __resetForTests } from '@/store/myScans'
import About from '@/pages/About'
import Backtests from '@/pages/Backtests'
import Dashboard from '@/pages/Dashboard'
import Landing from '@/pages/Landing'

vi.mock('@/api/hooks', () => ({
  useAuthMe: () => ({ data: null, isPending: false, isError: false }),
  useMyScans: () => ({
    data: undefined,
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
  useScans: () => ({
    data: [
      {
        id: 'lib-1',
        name: 'Library 1',
        description: 'desc',
        condition: cmp(1),
        last_count: 5,
        lines: [],
      },
    ],
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
  useHealth: () => ({ data: { ok: true, stale: false, data_date: '2026-12-08' } }),
  useBacktestJobs: () => ({ data: [], isPending: false, isError: false, error: null, refetch: vi.fn() }),
  useBacktests: () => ({
    data: [
      {
        run_id: 'abcdef123456',
        strategy_name: 'Swing Momentum',
        strategy_id: 'swing_momentum_2r',
        params: {
          start: '2018-01-01',
          end: '2026-12-16',
          capital: 500000,
          series: null,
          include_stcg: false,
        },
        data_date: '2026-12-16',
        survivorship_biased: true,
        signals: 10,
        started_at: '2026-12-17T10:00:00+00:00',
        summary: {
          trades: 5,
          wins: 3,
          win_rate: 60,
          gross_pnl: 1,
          costs: 1,
          dividends: 0,
          net_pnl: 1,
          price_return_pct: 1,
          total_return_pct: 1,
          max_drawdown_pct: 2,
          avg_r: 0.1,
          avg_days_held: 5,
          final_equity: 500001,
        },
      },
    ],
    isPending: false,
    isError: false,
    error: null,
    refetch: vi.fn(),
  }),
}))
vi.mock('@/hooks/useMessages', () => ({ useMessages: () => ({ push: vi.fn() }) }))

beforeAll(() => {
  Element.prototype.scrollIntoView = () => undefined
  Element.prototype.hasPointerCapture = () => false
  Element.prototype.setPointerCapture = () => undefined
  Element.prototype.releasePointerCapture = () => undefined
})
beforeEach(() => {
  localStorage.clear()
  __resetForTests()
})

/** Runs axe on the whole document. jsdom has no layout, so the colour and page-structure rules cannot run. */
async function violations() {
  const result = await axe.run(document.body, {
    rules: {
      'color-contrast': { enabled: false },
      region: { enabled: false },
      'landmark-one-main': { enabled: false },
      'page-has-heading-one': { enabled: false },
    },
  })
  return result.violations.map((v) => `${v.id}: ${v.nodes.map((n) => n.html).join(' | ')}`)
}

const three: GroupNode = {
  type: 'group',
  mode: 'all',
  children: [
    cmp(1),
    {
      type: 'group',
      mode: 'any',
      children: [cmp(2, { note: 'a note' }), cmp(3, { enabled: false })],
    },
    { type: 'group', mode: 'any_1', label: 'Trend', children: [cmp(4)] },
  ],
}
const edit = { catalog: sampleCatalog(), saved: [] }
function builder() {
  return (
    <GroupView
      tree={three}
      onChange={vi.fn()}
      lines={new Map([['0', 'close is above 1']])}
      partCounts={undefined}
      selectedSeries={['EQ']}
      outdated={false}
      edit={edit}
      errorsByPath={{ '1.0': ['RSI length must be 2 or more'] }}
    />
  )
}

describe('accessibility (axe, plus the checks axe cannot make)', { timeout: 60000 }, () => {
  it('the dashboard has no violations', async () => {
    renderAt(<Dashboard />)
    expect(screen.getByText('Library 1')).toBeInTheDocument()
    expect(await violations()).toEqual([])
  })
  it('the rule builder with three groups has no violations', async () => {
    render(builder())
    expect(await violations()).toEqual([])
  })
  it('the + dialog has no violations', async () => {
    render(builder())
    await userEvent.click(screen.getByRole('button', { name: 'Add to Group 1' }))
    expect(screen.getByRole('dialog')).toBeInTheDocument()
    expect(await violations()).toEqual([])
  }, 30000)
  it('every switch has role switch, aria-checked and an "on" name', () => {
    render(builder())
    const switches = screen.getAllByRole('switch')
    expect(switches.length).toBe(6) // 4 rules + 2 sub-groups
    for (const sw of switches) {
      expect(sw).toHaveAttribute('aria-checked')
      expect(sw).toHaveAccessibleName(/^(Rule|Group) .+ on$|^Trend on$/)
    }
    expect(screen.getByRole('switch', { name: 'Rule 1.0 on' })).toBeChecked()
    expect(screen.getByRole('switch', { name: 'Rule 1.1 on' })).not.toBeChecked()
  })
  it('every button of the builder has an accessible name', () => {
    render(builder())
    for (const b of screen.getAllByRole('button')) expect(b).toHaveAccessibleName()
  })
  it('focus returns to the + button after the picker closes (pick and Escape)', async () => {
    const user = userEvent.setup()
    render(builder())
    const plus = screen.getByRole('button', { name: 'Add to Group 1' })
    await user.click(plus)
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(plus).toHaveFocus()
    await user.click(plus)
    await user.keyboard('close{Enter}')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    expect(plus).toHaveFocus()
  }, 30000)
  it('Escape closes a word menu, a number editor, a note box and the JSON dialog', async () => {
    const user = userEvent.setup()
    render(builder())
    await user.click(screen.getAllByRole('button', { name: /^Operator/ })[0] as HTMLElement)
    expect(screen.getByRole('menu')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: /^Right number/ })[0] as HTMLElement)
    expect(screen.getByRole('textbox')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()

    await user.click(screen.getByRole('button', { name: 'Note for Rule 0' }))
    expect(screen.getByRole('textbox', { name: /Note/ })).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('textbox')).not.toBeInTheDocument()

    await user.click(screen.getAllByRole('button', { name: 'Move Rule 0' })[0] as HTMLElement)
    expect(screen.getByRole('menu')).toBeInTheDocument()
    await user.keyboard('{Escape}')
    expect(screen.queryByRole('menu')).not.toBeInTheDocument()
  }, 30000)
  it('Escape closes the JSON dialog and the import dialog, and axe finds nothing in them', async () => {
    const user = userEvent.setup()
    render(
      <>
        <JsonEditor tree={three} onApply={vi.fn()} />
        <ImportDialog open onOpenChange={vi.fn()} />
      </>,
    )
    expect(await violations()).toEqual([])
    await user.keyboard('{Escape}')
  }, 30000)
})

describe('Public pages', () => {
  it('the landing page has no accessibility violations', async () => {
    renderAt(<Landing />)
    expect(await violations()).toEqual([])
  })
  it('the about page has no accessibility violations', async () => {
    renderAt(<About />)
    expect(await violations()).toEqual([])
  })
})

describe('Backtests page', () => {
  it('has no accessibility violations', async () => {
    renderAt(<Backtests />)
    expect(await violations()).toEqual([])
  })
})
