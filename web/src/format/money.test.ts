import { formatCrore, formatPlainNumber, formatPrice, formatRupees, formatVolume } from './money'

describe('money formats', () => {
  it('groups rupees the Indian way', () => {
    expect(formatRupees(250000)).toBe('2,50,000')
    expect(formatRupees(999)).toBe('999')
    expect(formatRupees(12345678)).toBe('1,23,45,678')
    expect(formatRupees(-250000)).toBe('−2,50,000')
    expect(formatRupees(null)).toBe('—')
  })
  it('formats market cap in crore', () => {
    expect(formatCrore(5210.4)).toBe('₹5,210 cr')
    expect(formatCrore(null)).toBe('—')
  })
  it('formats volume in lakh and crore', () => {
    expect(formatVolume(310000)).toBe('3.1 L')
    expect(formatVolume(24000000)).toBe('2.4 Cr')
    expect(formatVolume(9_999_999)).toBe('1.0 Cr')
    expect(formatVolume(9_995_000)).toBe('1.0 Cr')
    expect(formatVolume(9_940_000)).toBe('99.4 L')
    expect(formatVolume(85000)).toBe('85,000')
    expect(formatVolume(null)).toBe('—')
  })

  it('formats a share price with the rupee sign and two decimals', () => {
    expect(formatPrice(412.5)).toBe('₹412.50')
    expect(formatPrice(250000)).toBe('₹2,50,000.00')
    expect(formatPrice(null)).toBe('—')
  })
  it('formats a plain number with at most two decimals', () => {
    expect(formatPlainNumber(389.5)).toBe('389.5')
    expect(formatPlainNumber(61.456)).toBe('61.46')
    expect(formatPlainNumber(null)).toBe('—')
  })
})
