import { render, screen } from '@testing-library/react'
import { act } from 'react'
import { MessageStrip } from './MessageStrip'
import { useMessages } from '@/hooks/useMessages'

describe('useMessages', () => {
  it('shows pushed text in the strip', async () => {
    render(<MessageStrip />)
    const { push } = useMessages()
    act(() => {
      push('success', 'Scan finished in 8.2 s')
    })
    expect(await screen.findByText('Scan finished in 8.2 s')).toBeInTheDocument()
  })
})
