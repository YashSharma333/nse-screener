import { render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { RunBar } from './RunBar'

const base = {
  phase: 'idle' as const,
  elapsedSeconds: 0,
  attempt: 0,
  onRun: vi.fn(),
  onCancel: vi.fn(),
}

describe('RunBar', () => {
  it('runs from idle and hides Cancel and the progress bar', async () => {
    const onRun = vi.fn()
    render(<RunBar {...base} onRun={onRun} />)
    await userEvent.click(screen.getByRole('button', { name: 'Run' }))
    expect(onRun).toHaveBeenCalled()
    expect(screen.queryByRole('button', { name: 'Cancel' })).toBeNull()
    expect(screen.queryByRole('progressbar')).toBeNull()
  })

  it('while running: disabled Run, elapsed text, indeterminate bar, Cancel', async () => {
    const onCancel = vi.fn()
    render(<RunBar {...base} phase="running" elapsedSeconds={3} attempt={1} onCancel={onCancel} />)
    expect(screen.getByRole('button', { name: 'Run' })).toBeDisabled()
    expect(screen.getByText('Scanning… 3 s')).toBeInTheDocument()
    const bar = screen.getByRole('progressbar', { name: 'Scan in progress' })
    expect(bar).toHaveAttribute('aria-busy', 'true')
    expect(bar).not.toHaveAttribute('aria-valuenow')
    await userEvent.click(screen.getByRole('button', { name: 'Cancel' }))
    expect(onCancel).toHaveBeenCalled()
  })

  it('shows the waiting message in a status region', () => {
    render(<RunBar {...base} phase="waiting" elapsedSeconds={6} attempt={2} />)
    expect(screen.getByRole('status')).toHaveTextContent(
      'Another scan is running, trying again… (attempt 2 of 6)',
    )
    expect(screen.getByRole('button', { name: 'Cancel' })).toBeInTheDocument()
  })

  it('disabledReason disables Run and shows the reason', () => {
    render(<RunBar {...base} disabledReason="Fix the rules first" />)
    const run = screen.getByRole('button', { name: 'Run' })
    expect(run).toBeDisabled()
    expect(run).toHaveAttribute('title', 'Fix the rules first')
  })

  it('shows disabledReason as visible text linked to Run', () => {
    render(<RunBar {...base} disabledReason="Fix the rules first" />)
    const run = screen.getByRole('button', { name: 'Run' })
    const reason = screen.getByText('Fix the rules first')
    expect(reason).toBeVisible()
    expect(run).toHaveAttribute('aria-describedby', reason.id)
  })

  it('moves focus to Cancel when a run starts and back to Run when it ends', () => {
    const { rerender } = render(<RunBar {...base} />)
    screen.getByRole('button', { name: 'Run' }).focus()
    rerender(<RunBar {...base} phase="running" attempt={1} />)
    expect(screen.getByRole('button', { name: 'Cancel' })).toHaveFocus()
    rerender(<RunBar {...base} phase="done" attempt={1} />)
    expect(screen.getByRole('button', { name: 'Run' })).toHaveFocus()
  })

  it('does not take focus back if focus was elsewhere when the run ended', () => {
    const { rerender } = render(
      <div>
        <button>Other</button>
        <RunBar {...base} phase="running" attempt={1} />
      </div>,
    )
    screen.getByRole('button', { name: 'Other' }).focus()
    rerender(
      <div>
        <button>Other</button>
        <RunBar {...base} phase="done" attempt={1} />
      </div>,
    )
    expect(screen.getByRole('button', { name: 'Other' })).toHaveFocus()
  })
})
