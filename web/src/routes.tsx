import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import NotFound from './pages/NotFound'
import Watchlist from './pages/Watchlist'

// The screener (table, chart, rule builder) is the heavy page, so it loads on first visit.
const Screener = lazy(() => import('./pages/Screener'))
const Stock = lazy(() => import('./pages/Stock'))

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route
        path="/scan/:id"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Screener />
          </Suspense>
        }
      />
      <Route
        path="/stock/:symbol"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Stock />
          </Suspense>
        }
      />
      <Route path="/watchlist" element={<Watchlist />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
