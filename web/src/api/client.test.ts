import { afterEach, describe, expect, it, vi } from 'vitest'
import { apiGet, apiPost } from './client'
import { ApiError } from './errors'

function stubFetch(response: Response | Error) {
  const fn = vi.fn(() =>
    response instanceof Error ? Promise.reject(response) : Promise.resolve(response),
  )
  vi.stubGlobal('fetch', fn)
  return fn
}

async function caught(promise: Promise<unknown>): Promise<ApiError> {
  try {
    await promise
  } catch (error) {
    expect(error).toBeInstanceOf(ApiError)
    return error as ApiError
  }
  throw new Error('expected the call to throw')
}

afterEach(() => {
  vi.unstubAllGlobals()
})

describe('api client', () => {
  it('returns the parsed JSON body on success', async () => {
    stubFetch(Response.json({ status: 'ok' }))
    expect(await apiGet<{ status: string }>('/api/health')).toEqual({ status: 'ok' })
  })

  it('posts a JSON body', async () => {
    const fn = stubFetch(Response.json({ ok: true }))
    await apiPost('/api/conditions/check', { condition: { type: 'number' } })
    const [url, init] = fn.mock.calls[0] as unknown as [string, RequestInit]
    expect(url).toBe('/api/conditions/check')
    expect(init.method).toBe('POST')
    expect(init.body).toBe(JSON.stringify({ condition: { type: 'number' } }))
    expect(new Headers(init.headers).get('Content-Type')).toBe('application/json')
  })

  it('reads Retry-After on a 429', async () => {
    stubFetch(
      Response.json(
        { detail: 'Another scan is running' },
        { status: 429, headers: { 'Retry-After': '5' } },
      ),
    )
    const error = await caught(apiPost('/api/scan', {}))
    expect(error.status).toBe(429)
    expect(error.retryAfter).toBe(5)
    expect(error.detail).toBe('Another scan is running')
  })

  it('uses the detail of a 422', async () => {
    stubFetch(Response.json({ detail: 'Every rule is switched off' }, { status: 422 }))
    const error = await caught(apiPost('/api/scan', {}))
    expect(error.status).toBe(422)
    expect(error.detail).toBe('Every rule is switched off')
  })

  it('turns a network failure into status 0', async () => {
    stubFetch(new TypeError('Failed to fetch'))
    const error = await caught(apiGet('/api/meta'))
    expect(error.status).toBe(0)
    expect(error.detail).toBe('Cannot reach the server.')
  })

  it('gives a fixed sentence for a 500 with a non-JSON body', async () => {
    stubFetch(new Response('<html>Bad gateway</html>', { status: 500 }))
    const error = await caught(apiGet('/api/meta'))
    expect(error.status).toBe(500)
    expect(error.detail).toBe('Something went wrong on the server.')
  })
})
