import { defineConfig, devices } from '@playwright/test'

// One fixed port, so the base URL and the dev server cannot disagree.
const PORT = 5179
const BASE_URL = `http://127.0.0.1:${String(PORT)}`

// The specs answer every /api call themselves from recorded files (e2e/fixtures), so no API runs.
export default defineConfig({
  testDir: 'e2e',
  fullyParallel: false,
  workers: 1,
  retries: 0,
  forbidOnly: !!process.env.CI,
  timeout: 30_000,
  // A cold Vite transform of the lazy Screener chunk and the chart import can exceed 5 s.
  expect: { timeout: 10_000 },
  reporter: [['list']],
  use: { baseURL: BASE_URL, trace: 'retain-on-failure' },
  projects: [{ name: 'chromium', use: { ...devices['Desktop Chrome'] } }],
  webServer: {
    command: `npm run dev -- --host 127.0.0.1 --port ${String(PORT)} --strictPort`,
    url: BASE_URL,
    reuseExistingServer: false,
    timeout: 60_000,
  },
})
