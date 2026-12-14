import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { vi } from 'vitest'
import { GroupView } from './GroupView'
import { sampleTree } from '@/model/fixtures'
import { sampleCatalog } from '@/model/samples/catalog'

const renders = vi.hoisted(() => ({ n: 0 }))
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
  })
})
