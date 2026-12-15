import { mkdtempSync, mkdirSync, rmSync, symlinkSync, writeFileSync } from 'node:fs'
import { spawnSync } from 'node:child_process'
import { dirname } from 'node:path'
import { fileURLToPath } from 'node:url'
import { afterEach } from 'vitest'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { randomBytes } from 'node:crypto'
import { checkBundle } from './checkBundle.mjs'

const budget = { maxMainGzipKb: 250, lazyChunkPrefix: 'lightweight-charts' }

/** A fake dist: index.html naming the main script and any preloads; `main` is the main chunk's text. */
const made = []
function temp() {
  const dir = mkdtempSync(join(tmpdir(), 'bundle-'))
  made.push(dir)
  return dir
}
afterEach(() => {
  for (const d of made.splice(0)) rmSync(d, { recursive: true, force: true })
})

function dist({ main, preload = [], mainImports = '', noChart = false }) {
  const dir = temp()
  mkdirSync(join(dir, 'assets'))
  writeFileSync(join(dir, 'assets', 'index-abc.js'), mainImports + main)
  if (!noChart) writeFileSync(join(dir, 'assets', 'lightweight-charts.production-xyz.js'), 'chart')
  const links = preload.map((p) => `<link rel="modulepreload" href="/assets/${p}">`).join('')
  writeFileSync(
    join(dir, 'index.html'),
    `<html><head><script type="module" src="/assets/index-abc.js"></script>${links}</head></html>`,
  )
  return dir
}
// random bytes do not compress: this many bytes is about this many kB gzipped
const kb = (n) => randomBytes(n * 1024).toString('base64')

describe('checkBundle', () => {
  it('passes a small main chunk', () => {
    const r = checkBundle(dist({ main: 'x'.repeat(1000) }), budget)
    expect(r.ok).toBe(true)
    expect(r.problems).toEqual([])
  })

  it('fails a synthetic 300 kB chunk with a clear message', () => {
    const r = checkBundle(dist({ main: kb(300) }), budget)
    expect(r.ok).toBe(false)
    expect(r.mainGzipKb).toBeGreaterThan(250)
    expect(r.problems[0]).toMatch(/main chunk .*kB gzipped, which is over the 250 kB limit/)
  })

  it('fails when the dashboard preloads the charts chunk', () => {
    const r = checkBundle(
      dist({ main: 'x', preload: ['lightweight-charts.production-xyz.js'] }),
      budget,
    )
    expect(r.ok).toBe(false)
    expect(r.problems.join(' ')).toMatch(/lightweight-charts.*loaded with the dashboard/)
  })

  it('fails when the main chunk imports the charts chunk statically but allows a dynamic import', () => {
    const bad = checkBundle(
      dist({ main: 'x', mainImports: 'import{a}from"./lightweight-charts.production-xyz.js";' }),
      budget,
    )
    expect(bad.ok).toBe(false)
    const good = checkBundle(
      dist({ main: 'import("./lightweight-charts.production-xyz.js")' }),
      budget,
    )
    expect(good.ok).toBe(true)
  })

  it('fails when there is no built index.html', () => {
    const dir = temp()
    const r = checkBundle(dir, budget)
    expect(r.ok).toBe(false)
    expect(r.problems[0]).toMatch(/Run npm run build first/)
  })

  it('fails when no file in assets matches the lazy chunk prefix (a rename would hide the check)', () => {
    const r = checkBundle(dist({ main: 'x', noChart: true }), budget)
    expect(r.ok).toBe(false)
    expect(r.problems.join(' ')).toMatch(/No file in assets starts with lightweight-charts/)
  })

  it('fails on a side-effect static import of the charts chunk too', () => {
    const r = checkBundle(
      dist({ main: 'x', mainImports: 'import"./lightweight-charts.production-xyz.js";' }),
      budget,
    )
    expect(r.ok).toBe(false)
    expect(r.problems.join(' ')).toMatch(/imports lightweight-charts statically/)
  })

  it('prints the OK line when started through a symlink, for the dist it is given', () => {
    const link = join(temp(), 'check.mjs')
    symlinkSync(join(dirname(fileURLToPath(import.meta.url)), 'checkBundle.mjs'), link)
    const r = spawnSync(process.execPath, [link, dist({ main: 'x'.repeat(1000) })], {
      encoding: 'utf8',
    })
    expect(r.status).toBe(0)
    expect(r.stdout).toMatch(
      /^Bundle OK: main chunk 0\.\d kB gzipped \(limit 250 kB\), lightweight-charts loads on demand\.\n$/,
    )
  })
})
