import { ApiError } from './errors'
import { createQueryClient, shouldRetry } from './queryClient'

describe('shouldRetry', () => {
  it.each([404, 408, 422, 429, 503])('never retries status %i', (status) => {
    expect(shouldRetry(0, new ApiError(status, 'x'))).toBe(false)
  })
  it('retries other failures once', () => {
    expect(shouldRetry(0, new ApiError(500, 'x'))).toBe(true)
    expect(shouldRetry(1, new ApiError(500, 'x'))).toBe(false)
    expect(shouldRetry(0, new ApiError(0, 'Cannot reach the server.'))).toBe(true)
    expect(shouldRetry(0, new Error('boom'))).toBe(true)
    expect(shouldRetry(1, new Error('boom'))).toBe(false)
  })
})

describe('createQueryClient', () => {
  it('uses the retry rule for queries with a short delay', () => {
    const options = createQueryClient().getDefaultOptions().queries
    expect(options?.retry).toBe(shouldRetry)
    expect(options?.retryDelay).toBe(500)
  })
})
