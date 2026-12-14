import { act, render, screen } from '@testing-library/react'
import userEvent from '@testing-library/user-event'
import { createMemoryRouter, Link, RouterProvider } from 'react-router-dom'
import { vi } from 'vitest'
import { LeaveGuard } from './LeaveGuard'

function setup(when: boolean, onSave: () => boolean = () => true) {
  const router = createMemoryRouter(
    [
      {
        path: '/',
        element: (
          <>
            <p>page one</p>
            <LeaveGuard when={when} onSave={onSave} />
            <Link to="/other">go on</Link>
          </>
        ),
      },
      { path: '/other', element: <p>page two</p> },
    ],
    { initialEntries: ['/'] },
  )
  render(<RouterProvider router={router} />)
  return { router, user: userEvent.setup() }
}

describe('LeaveGuard', () => {
  it('lets the user leave without a question when nothing is unsaved', async () => {
    const { user } = setup(false)
    await user.click(screen.getByRole('link', { name: 'go on' }))
    expect(screen.getByText('page two')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
  it('asks Save / Discard / Stay when something is unsaved; Stay keeps the page', async () => {
    const { user } = setup(true)
    await user.click(screen.getByRole('link', { name: 'go on' }))
    expect(screen.getByRole('dialog', { name: 'Save as my scan?' })).toBeInTheDocument()
    await user.click(screen.getByRole('button', { name: 'Stay' }))
    expect(screen.getByText('page one')).toBeInTheDocument()
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
  })
  it('Discard leaves without saving', async () => {
    const onSave = vi.fn(() => true)
    const { user } = setup(true, onSave)
    await user.click(screen.getByRole('link', { name: 'go on' }))
    await user.click(screen.getByRole('button', { name: 'Discard' }))
    expect(screen.getByText('page two')).toBeInTheDocument()
    expect(onSave).not.toHaveBeenCalled()
  })
  it('Save stores, then leaves; a failed save keeps the page and says so', async () => {
    const onSave = vi.fn(() => false)
    const { user } = setup(true, onSave)
    await user.click(screen.getByRole('link', { name: 'go on' }))
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.getByRole('alert')).toHaveTextContent('It could not be saved.')
    expect(screen.getByText('page one')).toBeInTheDocument()
    onSave.mockReturnValue(true)
    await user.click(screen.getByRole('button', { name: 'Save' }))
    expect(screen.getByText('page two')).toBeInTheDocument()
  })
  it('does nothing under a plain router (no data router)', async () => {
    const { MemoryRouter } = await import('react-router-dom')
    render(
      <MemoryRouter>
        <LeaveGuard when onSave={() => true} />
        <p>fine</p>
      </MemoryRouter>,
    )
    expect(screen.getByText('fine')).toBeInTheDocument()
  })
  it('does not ask for a change of the search part or an in-page replace, only for another page', async () => {
    const router = createMemoryRouter(
      [
        {
          path: '/',
          element: (
            <>
              <p>page one</p>
              <LeaveGuard when onSave={() => true} />
            </>
          ),
        },
        { path: '/other', element: <p>page two</p> },
      ],
      { initialEntries: ['/?series=EQ'] },
    )
    render(<RouterProvider router={router} />)
    await act(async () => {
      await router.navigate('/?series=BE')
    })
    await act(async () => {
      await router.navigate('/?series=SM', { replace: true })
    })
    expect(router.state.location.search).toBe('?series=SM')
    expect(screen.queryByRole('dialog')).not.toBeInTheDocument()
    await act(async () => {
      await router.navigate('/other')
    })
    expect(screen.getByRole('dialog', { name: 'Save as my scan?' })).toBeInTheDocument()
    expect(router.state.location.pathname).toBe('/')
  })
})
