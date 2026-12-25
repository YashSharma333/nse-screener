import { useEffect } from 'react'
import { apiDelete, apiGet, apiPost } from '@/api/client'
import { useAuthMe } from '@/api/hooks'
import type { WatchlistResponse } from '@/api/types'
import {
  MAX_WATCHLIST,
  getWatchlistSymbols,
  replaceWatchlist,
  setWatchlistSync,
} from '@/store/watchlist'

/** Keeps the local watchlist store synchronized with `/api/watchlist` while signed in. */
export function WatchlistSync() {
  const auth = useAuthMe()
  const userId = auth.data?.id ?? null

  useEffect(() => {
    if (userId === null) {
      setWatchlistSync(null)
      return
    }

    const state = { cancelled: false }
    const isCancelled = () => state.cancelled

    const applyServer = (res: WatchlistResponse) => {
      if (!isCancelled()) replaceWatchlist(res.symbols)
    }

    setWatchlistSync({
      add: (symbol) => {
        void apiPost<WatchlistResponse>('/api/watchlist', { symbol })
          .then(applyServer)
          .catch(() => {
            // Keep optimistic local update if offline; next sign-in or reload re-syncs.
          })
      },
      remove: (symbol) => {
        void apiDelete<WatchlistResponse>(`/api/watchlist/${encodeURIComponent(symbol)}`)
          .then(applyServer)
          .catch(() => {
            // Keep optimistic local update if offline; next sign-in or reload re-syncs.
          })
      },
      clear: (removed) => {
        void Promise.allSettled(
          removed.map((symbol) =>
            apiDelete<WatchlistResponse>(`/api/watchlist/${encodeURIComponent(symbol)}`),
          ),
        )
      },
    })

    // Initial pull + merge any symbols starred before signing in.
    void apiGet<WatchlistResponse>('/api/watchlist')
      .then(async (server) => {
        if (isCancelled()) return
        const local = getWatchlistSymbols()
        const serverSet = new Set(server.symbols.map((s) => s.trim().toUpperCase()))
        const localOnly = local.filter((s) => !serverSet.has(s))

        if (localOnly.length === 0) {
          replaceWatchlist(server.symbols)
          return
        }

        const merged = [...server.symbols, ...localOnly].slice(0, MAX_WATCHLIST)
        replaceWatchlist(merged)

        const results = await Promise.allSettled(
          localOnly
            .slice(0, Math.max(0, MAX_WATCHLIST - server.symbols.length))
            .map((symbol) => apiPost<WatchlistResponse>('/api/watchlist', { symbol })),
        )
        const lastOk = [...results]
          .reverse()
          .find((r): r is PromiseFulfilledResult<WatchlistResponse> => r.status === 'fulfilled')
        if (lastOk !== undefined && !isCancelled()) {
          replaceWatchlist(lastOk.value.symbols)
        }
      })
      .catch(() => {
        // Keep local cache if server fetch fails.
      })

    return () => {
      state.cancelled = true
      setWatchlistSync(null)
    }
  }, [userId])

  return null
}
