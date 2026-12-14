import { mkdtempSync, mkdirSync, writeFileSync } from 'node:fs'
import { tmpdir } from 'node:os'
import { join } from 'node:path'
import { randomBytes } from 'node:crypto'
import { checkBundle } from './checkBundle.mjs'

const budget = { maxMainGzipKb: 250, lazyChunkPrefix: 'lightweight-charts' }

/** A fake dist: index.html naming the main script and any preloads; `main` is the main chunk's text. */
function dist({ main, preload = [], mainImports = '' }) {
  const dir = mkdtempSync(join(tmpdir(), 'bundle-'))
  mkdirSync(join(dir, 'assets'))
  writeFileSync(join(dir, 'assets', 'index-abc.js'), mainImports + main)
  writeFileSync(join(dir, 'assets', 'lightweight-charts.production-xyz.js'), 'chart')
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
    const dir = mkdtempSync(join(tmpdir(), 'bundle-'))
    const r = checkBundle(dir, budget)
    expect(r.ok).toBe(false)
    expect(r.problems[0]).toMatch(/Run npm run build first/)
  })
})
