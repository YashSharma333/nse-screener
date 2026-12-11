import { formatChange } from './percent'

describe('formatChange', () => {
  it('signs positive changes', () => {
    expect(formatChange(2.449)).toEqual({ text: '+2.45%', tone: 'up' })
  })
  it('uses a real minus sign for negatives', () => {
    expect(formatChange(-1.2)).toEqual({ text: '−1.20%', tone: 'down' })
  })
  it('treats zero as flat', () => {
    expect(formatChange(0).tone).toBe('flat')
    expect(formatChange(0).text).toBe('0.00%')
    expect(formatChange(-0.001).tone).toBe('flat')
  })
  it('handles missing values', () => {
    expect(formatChange(null)).toEqual({ text: '—', tone: 'none' })
  })
})
