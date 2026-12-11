import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import NotFound from './pages/NotFound'
import Stock from './pages/Stock'
import Watchlist from './pages/Watchlist'

// The screener (table, chart, rule builder) is the heavy page, so it loads on first visit.
const Screener = lazy(() => import('./pages/Screener'))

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
      <Route path="/stock/:symbol" element={<Stock />} />
      <Route path="/watchlist" element={<Watchlist />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
