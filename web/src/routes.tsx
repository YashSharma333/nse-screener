import { lazy, Suspense } from 'react'
import { Route, Routes } from 'react-router-dom'
import Landing from './pages/Landing'
import NotFound from './pages/NotFound'

// Heavy and secondary pages load on first visit to keep the initial chunk well under budget.
const Dashboard = lazy(() => import('./pages/Dashboard'))
const About = lazy(() => import('./pages/About'))
const Screener = lazy(() => import('./pages/Screener'))
const Watchlist = lazy(() => import('./pages/Watchlist'))
const Stock = lazy(() => import('./pages/Stock'))
const Backtests = lazy(() => import('./pages/Backtests'))
const Backtest = lazy(() => import('./pages/Backtest'))
const Admin = lazy(() => import('./pages/Admin'))
const Pairs = lazy(() => import('./pages/Pairs'))

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Landing />} />
      <Route
        path="/dashboard"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Dashboard />
          </Suspense>
        }
      />
      <Route
        path="/about"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <About />
          </Suspense>
        }
      />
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
      <Route
        path="/admin"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Admin />
          </Suspense>
        }
      />
      <Route
        path="/pairs"
        element={
          <Suspense fallback={<p className="text-sm">Loading…</p>}>
            <Pairs />
          </Suspense>
        }
      />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
