import { QueryClient, QueryClientProvider } from '@tanstack/react-query'
import { act, renderHook } from '@testing-library/react'
import type { ReactNode } from 'react'
import { afterEach, beforeEach, vi } from 'vitest'
import { useCheck } from './useCheck'
import type { Node } from '@/model/tree'
import { sampleTree } from '@/model/fixtures'
import { removeAt, setEnabled } from '@/model/edit'

function wrapper() {
  const client = new QueryClient({ defaultOptions: { queries: { retry: false } } })
  return ({ children }: { children: ReactNode }) => (
    <QueryClientProvider client={client}>{children}</QueryClientProvider>
  )
}

// the page holds one tree object until an edit, so the hook is given a stable one
const STABLE = sampleTree()
type Answer = { ok: boolean; errors: Array<{ path: string; message: string }>; lines: unknown[] }
const OK: Answer = {
  ok: true,
  errors: [],
  lines: [{ path: '0', text: 'close is above 1', on: true }],
}
const pending: Array<{ body: unknown; resolve: (a: Answer) => void; reject: () => void }> = []
const fetchMock = vi.fn((_url: string, init: { body: string }) => {
  return new Promise<Response>((resolve, reject) => {
    pending.push({
      body: JSON.parse(init.body),
      resolve: (a) => {
        resolve(
          new Response(JSON.stringify(a), {
            status: 200,
            headers: { 'content-type': 'application/json' },
          }),
        )
      },
      reject: () => {
        reject(new TypeError('network'))
      },
    })
  })
})

beforeEach(() => {
  vi.useFakeTimers()
  pending.length = 0
  fetchMock.mockClear()
  vi.stubGlobal('fetch', fetchMock)
})
afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
})

async function tick(ms: number) {
  await act(async () => {
    await vi.advanceTimersByTimeAsync(ms)
  })
}

describe('useCheck', () => {
  it('is checking until the first answer, then ok with the plain-English lines', async () => {
    const { result } = renderHook(() => useCheck(STABLE), { wrapper: wrapper() })
    expect(result.current.status).toBe('checking')
    await tick(0)
    await act(async () => {
      pending[0]?.resolve(OK)
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.status).toBe('ok')
    expect(result.current.lines).toEqual(OK.lines)
    expect(result.current.notice).toBeNull()
  })
  it('three quick edits send one request 400 ms after the last, and checking shows meanwhile', async () => {
    const t0 = sampleTree()
    const { result, rerender } = renderHook(({ t }) => useCheck(t), {
      wrapper: wrapper(),
      initialProps: { t: t0 as Node },
    })
    await tick(0)
    await act(async () => {
      pending[0]?.resolve(OK)
      await vi.advanceTimersByTimeAsync(0)
    })
    const t1 = setEnabled(t0, '0', false)
    const t2 = setEnabled(t1, '1.0', false)
    const t3 = setEnabled(t2, '1.1', false)
    for (const t of [t1, t2, t3]) {
      rerender({ t })
      await tick(100)
    }
    expect(result.current.status).toBe('checking')
    await tick(299)
    expect(fetchMock).toHaveBeenCalledTimes(1)
    await tick(1)
    expect(fetchMock).toHaveBeenCalledTimes(2)
    expect(pending[1]?.body).toEqual({ condition: t3 })
  })
  it('ignores an answer for an older edit that arrives late', async () => {
    const t0 = sampleTree()
    const { result, rerender } = renderHook(({ t }) => useCheck(t), {
      wrapper: wrapper(),
      initialProps: { t: t0 as Node },
    })
    await tick(0) // request for t0 is in flight
    const t1 = setEnabled(t0, '0', false)
    rerender({ t: t1 })
    await tick(400) // request for t1
    expect(pending).toHaveLength(2)
    const fresh: Answer = { ok: true, errors: [], lines: [{ path: '0', text: 'NEW', on: false }] }
    await act(async () => {
      pending[1]?.resolve(fresh)
      await vi.advanceTimersByTimeAsync(0)
    })
    await act(async () => {
      pending[0]?.resolve({ ok: true, errors: [], lines: [{ path: '0', text: 'OLD', on: true }] })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.lines).toEqual(fresh.lines)
    expect(result.current.status).toBe('ok')
  })
  it('groups errors by path, root errors apart, and reports status errors', async () => {
    const { result } = renderHook(() => useCheck(STABLE), { wrapper: wrapper() })
    await tick(0)
    await act(async () => {
      pending[0]?.resolve({
        ok: false,
        errors: [
          { path: '1.0', message: 'RSI length must be 2 or more' },
          { path: '1.0', message: 'second problem' },
          { path: '', message: 'Every rule is switched off' },
        ],
        lines: [],
      })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.status).toBe('errors')
    expect(result.current.errorsByPath).toEqual({
      '1.0': ['RSI length must be 2 or more', 'second problem'],
    })
    expect(result.current.rootErrors).toEqual(['Every rule is switched off'])
    expect(result.current.firstError).toBe('RSI length must be 2 or more')
  })
  it('a failed request is "ok" with a quiet notice and never blocks', async () => {
    const { result } = renderHook(() => useCheck(STABLE), { wrapper: wrapper() })
    await tick(0)
    await act(async () => {
      pending[0]?.reject()
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.status).toBe('ok')
    expect(result.current.notice).toBe('Could not check the rule just now.')
  })
  it('keeps the last good lines while the next answer loads', async () => {
    const t0 = sampleTree()
    const { result, rerender } = renderHook(({ t }) => useCheck(t), {
      wrapper: wrapper(),
      initialProps: { t: t0 as Node },
    })
    await tick(0)
    await act(async () => {
      pending[0]?.resolve(OK)
      await vi.advanceTimersByTimeAsync(0)
    })
    rerender({ t: setEnabled(t0, '0', false) })
    await tick(500)
    expect(result.current.status).toBe('checking')
    expect(result.current.lines).toEqual(OK.lines)
  })
  it('an error answer does not wipe the texts of a tree that has the same rules', async () => {
    const t0 = sampleTree()
    const { result, rerender } = renderHook(({ t }) => useCheck(t), {
      wrapper: wrapper(),
      initialProps: { t: t0 as Node },
    })
    await tick(0)
    await act(async () => {
      pending[0]?.resolve(OK)
      await vi.advanceTimersByTimeAsync(0)
    })
    rerender({ t: setEnabled(t0, '0', false) })
    await tick(400)
    await act(async () => {
      pending[1]?.resolve({ ok: false, errors: [{ path: '', message: 'bad' }], lines: [] })
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.status).toBe('errors')
    expect(result.current.lines).toEqual(OK.lines)
  })
  it('shows no old texts once rules were moved or removed', async () => {
    const t0 = sampleTree()
    const { result, rerender } = renderHook(({ t }) => useCheck(t), {
      wrapper: wrapper(),
      initialProps: { t: t0 as Node },
    })
    await tick(0)
    await act(async () => {
      pending[0]?.resolve(OK)
      await vi.advanceTimersByTimeAsync(0)
    })
    expect(result.current.lines).toEqual(OK.lines)
    rerender({ t: removeAt(t0, '0') })
    await tick(500)
    expect(result.current.lines).toEqual([])
  })
})
