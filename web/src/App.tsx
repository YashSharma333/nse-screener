import { Header } from '@/components/layout/Header'
import { MessageStrip } from '@/components/layout/MessageStrip'
import { Sidebar } from '@/components/layout/Sidebar'
import { AppRoutes } from './routes'

export default function App() {
  return (
    <div className="flex min-h-screen flex-col bg-background text-foreground">
      <Header />
      <MessageStrip />
      <div className="flex flex-1 flex-col md:flex-row">
        <Sidebar />
        <main className="flex-1 p-4 pb-20 md:pb-4">
          <AppRoutes />
        </main>
      </div>
    </div>
  )
}
