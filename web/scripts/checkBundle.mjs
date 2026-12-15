// Bundle budget check: run after `npm run build` (npm run check:bundle). Reads the real dist/.
import { existsSync, readdirSync, readFileSync, realpathSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'
import { gzipSync } from 'node:zlib'

/** Asset file names that index.html loads or preloads, in order of appearance. */
function htmlAssets(html) {
  return [...html.matchAll(/(?:src|href)="\/?assets\/([^"]+\.js)"/g)].map((m) => m[1])
}

/** Checks `distDir` against `budget`; returns { ok, problems, mainGzipKb }. */
export function checkBundle(distDir, budget) {
  const indexPath = join(distDir, 'index.html')
  if (!existsSync(indexPath)) {
    return { ok: false, problems: [`No ${indexPath}. Run npm run build first.`], mainGzipKb: 0 }
  }
  const problems = []
  const assets = htmlAssets(readFileSync(indexPath, 'utf8'))
  const main = assets.find((a) => /^index-.*\.js$/.test(a))
  if (main === undefined) {
    return { ok: false, problems: ['index.html names no main script (index-*.js).'], mainGzipKb: 0 }
  }
  const mainText = readFileSync(join(distDir, 'assets', main))
  const mainGzipKb = gzipSync(mainText).length / 1024
  if (mainGzipKb > budget.maxMainGzipKb) {
    problems.push(
      `The main chunk ${main} is ${mainGzipKb.toFixed(1)} kB gzipped, which is over the ${String(budget.maxMainGzipKb)} kB limit. Load more code on demand (lazy import) or raise the limit in bundle-budget.json with a reason.`,
    )
  }
  const prefix = budget.lazyChunkPrefix
  // If the chunk was renamed, the checks below would pass for the wrong reason.
  if (!readdirSync(join(distDir, 'assets')).some((f) => f.startsWith(prefix))) {
    problems.push(
      `No file in assets starts with ${prefix}. Was the chunk renamed? Update lazyChunkPrefix in bundle-budget.json.`,
    )
  }
  for (const a of assets) {
    if (a.startsWith(prefix)) {
      problems.push(
        `${a} is loaded with the dashboard (named in index.html); ${prefix} must load on demand.`,
      )
    }
  }
  // A static import in the main chunk (`from"./lightweight-charts...js"` or `import"./..."`) loads it at start-up too.
  if (
    new RegExp(`(?:from|import)\\s*["']\\./${prefix}[^"']*["']`).test(mainText.toString('utf8'))
  ) {
    problems.push(
      `The main chunk imports ${prefix} statically, so it is loaded with the dashboard.`,
    )
  }
  return { ok: problems.length === 0, problems, mainGzipKb }
}

// Compare real paths: started through a symlink, argv[1] differs from the module's own path.
if (realpathSync(process.argv[1]) === realpathSync(fileURLToPath(import.meta.url))) {
  const root = join(dirname(fileURLToPath(import.meta.url)), '..')
  const budget = JSON.parse(readFileSync(join(root, 'bundle-budget.json'), 'utf8'))
  // Optional first argument: another dist folder (used by the tests); default is web/dist.
  const result = checkBundle(process.argv[2] ?? join(root, 'dist'), budget)
  if (result.ok) {
    console.log(
      `Bundle OK: main chunk ${result.mainGzipKb.toFixed(1)} kB gzipped (limit ${String(budget.maxMainGzipKb)} kB), ${budget.lazyChunkPrefix} loads on demand.`,
    )
  } else {
    for (const p of result.problems) console.error(`Bundle check failed: ${p}`)
    process.exit(1)
  }
}
