import { Route, Routes } from 'react-router-dom'
import Dashboard from './pages/Dashboard'
import NotFound from './pages/NotFound'
import Screener from './pages/Screener'
import Stock from './pages/Stock'
import Watchlist from './pages/Watchlist'

export function AppRoutes() {
  return (
    <Routes>
      <Route path="/" element={<Dashboard />} />
      <Route path="/scan/:id" element={<Screener />} />
      <Route path="/stock/:symbol" element={<Stock />} />
      <Route path="/watchlist" element={<Watchlist />} />
      <Route path="*" element={<NotFound />} />
    </Routes>
  )
}
