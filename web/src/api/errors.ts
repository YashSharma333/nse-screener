/** Any answer that is not 2xx, or a failure to reach the server (status 0). */
export class ApiError extends Error {
  readonly status: number
  readonly detail: string
  /** Seconds from the Retry-After header (429), when the server sent a number. */
  readonly retryAfter?: number

  constructor(status: number, detail: string, retryAfter?: number) {
    super(detail)
    this.name = 'ApiError'
    this.status = status
    this.detail = detail
    if (retryAfter !== undefined) this.retryAfter = retryAfter
  }
}

export const NETWORK_MESSAGE = 'Cannot reach the server.'

const STATUS_MESSAGES: Record<number, string> = {
  404: 'Not found.',
  408: 'The scan took too long. Try fewer rules or a narrower condition.',
  422: 'The request was not accepted. Check the rules and try again.',
  429: 'Another scan is running. Try again in a moment.',
  503: 'There is no data yet. Try again after the nightly update.',
}

export const GENERIC_MESSAGE = 'Something went wrong on the server.'

/** The sentence to show when the body has no `detail`. */
export function fallbackMessage(status: number): string {
  return STATUS_MESSAGES[status] ?? GENERIC_MESSAGE
}
