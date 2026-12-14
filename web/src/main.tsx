import { QueryClientProvider } from '@tanstack/react-query'
import { StrictMode } from 'react'
import { createRoot } from 'react-dom/client'
import { createBrowserRouter, RouterProvider } from 'react-router-dom'
import { createQueryClient } from './api/queryClient.ts'
import App from './App.tsx'
import './index.css'
import { syncTheme } from './lib/theme.ts'

syncTheme()
const queryClient = createQueryClient()
// A data router (not <BrowserRouter>) so a page can ask before the user leaves with unsaved edits.
const router = createBrowserRouter([{ path: '*', element: <App /> }])
const root = document.getElementById('root')
if (!root) throw new Error('Missing #root element')

createRoot(root).render(
  <StrictMode>
    <QueryClientProvider client={queryClient}>
      <RouterProvider router={router} />
    </QueryClientProvider>
  </StrictMode>,
)
