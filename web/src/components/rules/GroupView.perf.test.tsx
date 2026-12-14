import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { GroupView } from './GroupView'
import { sampleTree } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'

const renders = vi.hoisted(() => ({ n: 0 }))
// Note: RuleLine is replaced by a counter here, so these tests do not measure the cost of the real
// rule words (the heaviest part of a row); they only prove WHICH rows re-render.
vi.mock('./RuleLine', () => ({
  RuleLine: () => {
    renders.n += 1
    return <span>words</span>
  },
}))

beforeAll(() => {
  Element.prototype.scrollIntoView = () => undefined
})

describe('GroupView cost of the + picker', () => {
  it('typing in the picker search does not re-render the rules', async () => {
    render(
      <GroupView
        tree={sampleTree()}
        onChange={vi.fn()}
        lines={new Map()}
        partCounts={undefined}
        selectedSeries={[]}
        outdated={false}
        edit={{ catalog: sampleCatalog(), saved: [] }}
      />,
    )
    await userEvent.click(screen.getByRole('button', { name: 'Add to All rules' }))
    const before = renders.n
    await userEvent.type(screen.getByRole('combobox'), 'sma')
    expect(renders.n).toBe(before)
  }, 20000)
})

describe('GroupView cost of unrelated page renders', () => {
  it('a re-render with new but equal props does not re-render the rule rows', () => {
    const tree = sampleTree()
    const lines = new Map<string, string>()
    const edit = { catalog: sampleCatalog(), saved: [] }
    const view = () => (
      <GroupView
        tree={tree}
        onChange={vi.fn()}
        lines={lines}
        partCounts={undefined}
        selectedSeries={['EQ']}
        outdated={false}
        errorsByPath={{}}
        rootErrors={[]}
        edit={edit}
      />
    )
    const { rerender } = render(view())
    const before = renders.n
    expect(before).toBeGreaterThan(0)
    rerender(view())
    rerender(view())
    expect(renders.n).toBe(before)
  })
})
