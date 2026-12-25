import { ApiError, NETWORK_MESSAGE, fallbackMessage } from './errors'

function retryAfterSeconds(response: Response): number | undefined {
  const raw = response.headers.get('Retry-After')
  if (raw === null) return undefined
  const seconds = Number(raw)
  return Number.isFinite(seconds) && seconds >= 0 ? seconds : undefined
}

async function detailOf(response: Response): Promise<string> {
  try {
    const body: unknown = await response.json()
    if (typeof body === 'object' && body !== null && 'detail' in body) {
      const { detail } = body
      if (typeof detail === 'string' && detail !== '') return detail
    }
  } catch {
    // Not JSON: use the fixed sentence for the status.
  }
  return fallbackMessage(response.status)
}

async function request<T>(path: string, init: RequestInit): Promise<T> {
  let response: Response
  try {
    response = await fetch(path, { credentials: 'same-origin', ...init })
  } catch (error) {
    // An aborted request is the caller's own cancel; let it through unchanged.
    if (error instanceof DOMException && error.name === 'AbortError') throw error
    throw new ApiError(0, NETWORK_MESSAGE)
  }
  if (!response.ok) {
    throw new ApiError(response.status, await detailOf(response), retryAfterSeconds(response))
  }
  return (await response.json()) as T
}

export function apiGet<T>(path: string, init?: RequestInit): Promise<T> {
  return request<T>(path, { ...init, method: 'GET' })
}

export function apiPost<T>(path: string, body: unknown, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  return request<T>(path, { ...init, method: 'POST', headers, body: JSON.stringify(body) })
}

export function apiPatch<T>(path: string, body: unknown, init?: RequestInit): Promise<T> {
  const headers = new Headers(init?.headers)
  headers.set('Content-Type', 'application/json')
  return request<T>(path, { ...init, method: 'PATCH', headers, body: JSON.stringify(body) })
}

export function apiDelete<T>(path: string, init?: RequestInit): Promise<T> {
  return request<T>(path, { ...init, method: 'DELETE' })
}
