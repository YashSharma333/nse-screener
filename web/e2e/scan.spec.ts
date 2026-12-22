import { readFileSync } from 'node:fs'
import path from 'node:path'
import { expect, test, type Page, type Route } from '@playwright/test'

/** A recorded API answer (see scripts/record_e2e_fixtures.py). */
function fixture(name: string): unknown {
  return JSON.parse(
    readFileSync(path.join(import.meta.dirname, 'fixtures', `${name}.json`), 'utf8'),
  )
}

interface ScanRow {
  symbol: string
  series: string
}
const scan = fixture('scan') as { rows: ScanRow[] }
const scans = fixture('scans') as { condition: unknown }[]

const BUSY = { detail: 'Another scan is running. Try again in a few seconds.' }

interface Api {
  /** POST /api/scan bodies, in order. */
  scanBodies: unknown[]
  /** Calls no fixture answers: any entry fails the test. */
  unrouted: string[]
}

/** Answers every /api call from the recorded files; `scanAnswer` decides each scan request. */
async function serveApi(
  page: Page,
  scanAnswer: (call: number) => Parameters<Route['fulfill']>[0],
): Promise<Api> {
  const api: Api = { scanBodies: [], unrouted: [] }
  // Not the glob **/api/**: the dev server's own files (/src/api/client.ts) would match it too.
  await page.route(
    (url) => url.pathname.startsWith('/api/'),
    async (route) => {
      const request = route.request()
      const url = new URL(request.url())
      const key = `${request.method()} ${url.pathname}${url.search}`
      const json = (name: string) => route.fulfill({ json: fixture(name) })
      switch (key) {
        case 'GET /api/auth/me':
          return route.fulfill({ status: 401, json: { detail: 'Sign in with Google to continue.' } })
        case 'GET /api/health':
          return json('health')
        case 'GET /api/meta':
          return json('meta')
        case 'GET /api/scans':
          return json('scans')
        case 'GET /api/catalog':
          return json('catalog')
        case 'GET /api/stocks/AAA':
        case 'GET /api/stocks/AAA?days=250':
          return json('stock_AAA')
        case 'GET /api/stocks/AAA?days=63':
          return json('stock_AAA_days63')
        case 'POST /api/explain':
          return json('explain')
        case 'POST /api/conditions/check':
          return json('check')
        case 'POST /api/scan':
          api.scanBodies.push(request.postDataJSON())
          return route.fulfill(scanAnswer(api.scanBodies.length))
        default:
          api.unrouted.push(key)
          return route.fulfill({ status: 500, json: { detail: `No fixture for ${key}` } })
      }
    },
  )
  return api
}

const bodyRows = (page: Page) => page.locator('tbody tr[aria-rowindex]')

test('run a scan, filter by series without a new request, open a stock', async ({ page }) => {
  const api = await serveApi(page, () => ({ json: scan }))
  await page.goto('/dashboard')

  await page.getByRole('article').first().getByRole('button', { name: /^Run / }).click()

  // The default series is EQ only: one of the two recorded rows.
  await expect(page.getByRole('table')).toBeVisible()
  await expect(bodyRows(page)).toHaveCount(1)
  await expect(bodyRows(page).first()).toContainText('AAA')
  expect(api.scanBodies).toHaveLength(1)
  expect(api.scanBodies[0]).toEqual({ condition: scans[0]?.condition })

  // Adding a series in the root segment selector only filters the rows already received.
  await page.getByRole('button', { name: /^Segment filter:/ }).click()
  await page.getByRole('group', { name: 'Series' }).getByRole('button', { name: /^SM/ }).click()
  await page.keyboard.press('Escape')
  await expect(bodyRows(page)).toHaveCount(scan.rows.length)
  await expect(page.getByRole('table')).toContainText('BBB')
  expect(api.scanBodies).toHaveLength(1)

  // Hovering a symbol shows its 63-day chart on a canvas.
  const symbol = bodyRows(page).first().getByRole('button', { name: 'AAA' })
  await symbol.hover()
  await expect(page.getByRole('tooltip').locator('canvas').first()).toBeVisible()

  // Close the hover tooltip left by hover() so it cannot sit over the row, then open the drawer.
  await page.keyboard.press('Escape')
  await page.mouse.move(0, 0)
  await expect(page.getByRole('tooltip')).toBeHidden()
  await bodyRows(page).first().click()
  const drawer = page.getByRole('dialog', { name: 'AAA' })
  // The chart library loads on demand, so give the drawer's first paint more time.
  await expect(drawer).toBeVisible({ timeout: 15_000 })
  await expect(drawer.locator('canvas').first()).toBeVisible({ timeout: 15_000 })
  await expect(drawer.getByRole('region', { name: 'Why it matched' })).toBeVisible({
    timeout: 15_000,
  })
  await drawer.getByRole('link', { name: 'Open full page' }).click()
  await expect(page).toHaveURL(/\/stock\/AAA$/)

  expect(api.unrouted).toEqual([])
})

test('a busy server is retried and then the table appears', async ({ page }) => {
  // The page shows "trying again" for exactly Retry-After seconds. The first wait is 2 s, so the
  // assertion below cannot miss it on a slow machine; the second is 1 s (3 s of waiting in all).
  const api = await serveApi(page, (call) =>
    call <= 2
      ? { status: 429, headers: { 'Retry-After': call === 1 ? '2' : '1' }, json: BUSY }
      : { json: scan },
  )
  await page.goto('/dashboard')

  await page.getByRole('article').first().getByRole('button', { name: /^Run / }).click()

  await expect(page.getByText(/trying again/)).toBeVisible()
  await expect(page.getByRole('table')).toBeVisible()
  await expect(bodyRows(page)).toHaveCount(1)
  expect(api.scanBodies).toHaveLength(3)
  expect(api.unrouted).toEqual([])
})
