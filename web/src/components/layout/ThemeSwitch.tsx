import { Monitor, Moon, Sun } from 'lucide-react'
import { Button } from '@/components/ui/button'
import { nextTheme, useThemePreference, type ThemePreference } from '@/lib/theme'

const LABEL: Record<ThemePreference, string> = { light: 'Light', dark: 'Dark', system: 'System' }
const ICON = { light: Sun, dark: Moon, system: Monitor }

export function ThemeSwitch() {
  const [pref, setPref] = useThemePreference()
  const Icon = ICON[pref]
  return (
    <Button
      variant="ghost"
      size="sm"
      onClick={() => {
        setPref(nextTheme(pref))
      }}
      aria-label={`Theme: ${LABEL[pref]}. Click to change.`}
    >
      <Icon aria-hidden="true" />
      <span className="hidden sm:inline">{LABEL[pref]}</span>
    </Button>
  )
}
