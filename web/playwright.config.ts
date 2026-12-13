import { defineConfig, devices } from '@playwright/test'

// One fixed port, so the base URL and the dev server cannot disagree.
const PORT = 5179
const URL = `http://127.0.0.1:${String(PORT)}`

// The specs answer every /api call themselves from recorded files (e2e/fixtures), so no API runs.
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  reporter: [['list']],
  use: { baseURL: URL, trace: 'on-first-retry' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${String(PORT)} --strictPort`,
    url: URL,
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
