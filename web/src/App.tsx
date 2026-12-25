import { useLocation } from 'react-router-dom'
import { ErrorBoundary } from '@/components/layout/ErrorBoundary'
import { Header } from '@/components/layout/Header'
import { MessageStrip } from '@/components/layout/MessageStrip'
import { WatchlistSync } from '@/components/layout/WatchlistSync'
import { AppRoutes } from './routes'

export default function App() {
  const { pathname } = useLocation()
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <Header />
      <WatchlistSync />
      <MessageStrip />
      <main className="w-full flex-1 p-4">
        <ErrorBoundary resetKey={pathname}>
          <AppRoutes />
        </ErrorBoundary>
      </main>
    </div>
  )
}
