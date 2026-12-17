import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import NotFound from './pages/NotFound'

// The screener (table, chart, rule builder) is the heavy page, so it loads on first visit.
const Screener = lazy(() => import('./pages/Screener'))
const Watchlist = lazy(() => import('./pages/Watchlist'))
const Stock = lazy(() => import('./pages/Stock'))
const Backtests = lazy(() => import('./pages/Backtests'))
const Backtest = lazy(() => import('./pages/Backtest'))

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
      <Route
        path="/watchlist"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Watchlist />
          </Suspense>
        }
      />
      <Route
        path="/backtests"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Backtests />
          </Suspense>
        }
      />
      <Route
        path="/backtests/:id"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Backtest />
          </Suspense>
        }
      />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
