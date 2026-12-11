import { Toaster } from '@/components/ui/sonner'
import { useResolvedTheme } from '@/lib/theme'

export const MAX_VISIBLE_MESSAGES = 3

export function MessageStrip() {
  const theme = useResolvedTheme()
  return (
    <Toaster
      theme={theme}
      position="top-center"
      visibleToasts={MAX_VISIBLE_MESSAGES}
      closeButton
    />
  )
}
