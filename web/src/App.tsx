import { useLocation } from 'react-router-dom'
import { ErrorBoundary } from '@/components/layout/ErrorBoundary'
import { Header } from '@/components/layout/Header'
import { MessageStrip } from '@/components/layout/MessageStrip'
import { Sidebar } from '@/components/layout/Sidebar'
import { AppRoutes } from './routes'

export default function App() {
  const { pathname } = useLocation()
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <Header />
      <MessageStrip />
      <div className="flex flex-1 flex-col md:flex-row">
        <Sidebar />
        <main className="flex-1 p-4 pb-20 md:pb-4">
          <ErrorBoundary resetKey={pathname}>
            <AppRoutes />
          </ErrorBoundary>
        </main>
      </div>
    </div>
  )
}
