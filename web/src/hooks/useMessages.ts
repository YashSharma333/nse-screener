import { toast } from 'sonner'

export type MessageKind = 'info' | 'success' | 'warning' | 'error'

function push(kind: MessageKind, text: string): void {
  toast[kind](text)
}

const api = { push }

/** Short plain-language messages shown in the strip (at most 3 visible at once). */
export function useMessages() {
  return api
}
