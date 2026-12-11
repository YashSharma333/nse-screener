import { formatDay } from './dates'

describe('formatDay', () => {
  // The brief's example says Mon, but 8 Dec 2026 is a Tuesday.
  it('formats an ISO date', () => {
    expect(formatDay('2026-12-08')).toBe('Tue 8 Dec 2026')
    expect(formatDay('2026-01-01')).toBe('Thu 1 Jan 2026')
  })
})
