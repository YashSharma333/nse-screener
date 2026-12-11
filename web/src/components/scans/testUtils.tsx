import { render } from '@testing-library/react'
import { MemoryRouter, Route, Routes, useLocation } from 'react-router-dom'
import type { ReactElement } from 'react'
import type { CardScan } from './types'
import { cmp } from '@/model/fixtures'

function Where() {
  const l = useLocation()
  return <p data-testid="where">{l.pathname + l.search}</p>
}

/** Renders at "/" with a catch-all that shows the current location, to see where a click went. */
export function renderAt(ui: ReactElement) {
  return render(
    <MemoryRouter initialEntries={['/']}>
      <Routes>
        <Route path="/" element={ui} />
        <Route path="*" element={<Where />} />
      </Routes>
    </MemoryRouter>,
  )
}

export function libScan(i: number, extra: Partial<CardScan> = {}): CardScan {
  return {
    kind: 'library',
    id: `lib-${String(i)}`,
    name: `Library scan ${String(i)}`,
    description: `Description ${String(i)}`,
    condition: cmp(i),
    lines: [{ path: '', text: `close is above ${String(i)}`, on: true }],
    lastCount: null,
    ...extra,
  }
}
