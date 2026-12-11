import { formatDay, formatDayShort } from './dates'

describe('formatDay', () => {
  // The brief's example says Mon, but 8 Dec 2026 is a Tuesday.
  it('formats an ISO date', () => {
    expect(formatDay('2026-12-08')).toBe('Tue 8 Dec 2026')
    expect(formatDay('2026-01-01')).toBe('Thu 1 Jan 2026')
  })
  it('returns a dash for invalid input', () => {
    for (const bad of ['garbage', '2026-13-01', '2026-02-31', '', undefined, null, 20261208]) {
      expect(formatDay(bad)).toBe('—')
    }
  })
  it('accepts a timestamp-style string by its date part', () => {
    expect(formatDay('2026-12-08T10:00:00')).toBe('Tue 8 Dec 2026')
  })
})

describe('formatDayShort', () => {
  it('formats day and month only', () => {
    expect(formatDayShort('2026-12-08')).toBe('8 Dec')
    expect(formatDayShort('2026-01-01T10:00:00')).toBe('1 Jan')
  })
  it('returns a dash for invalid input', () => {
    for (const bad of ['garbage', '2026-02-31', '', undefined, null]) {
      expect(formatDayShort(bad)).toBe('—')
    }
  })
})
