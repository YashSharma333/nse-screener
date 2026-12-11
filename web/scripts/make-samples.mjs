// Copies the entry condition of every strategies/library/*.json into src/model/samples/ and
// records the part counts (the backend's rule: every JSON object) in counts.json.
import { mkdirSync, readdirSync, readFileSync, writeFileSync } from 'node:fs'
import { dirname, join } from 'node:path'
import { fileURLToPath } from 'node:url'

const here = dirname(fileURLToPath(import.meta.url))
const library = join(here, '..', '..', 'strategies', 'library')
const out = join(here, '..', 'src', 'model', 'samples')
mkdirSync(out, { recursive: true })

/** Number of JSON objects in a tree, params included: the rule of the API's 300-part limit. */
function count(root) {
  let total = 0
  const pending = [root]
  while (pending.length > 0) {
    const item = pending.pop()
    if (Array.isArray(item)) pending.push(...item)
    else if (item !== null && typeof item === 'object') {
      total += 1
      pending.push(...Object.values(item))
    }
  }
  return total
}

const counts = {}
for (const file of readdirSync(library)
  .filter((name) => name.endsWith('.json'))
  .sort()) {
  const strategy = JSON.parse(readFileSync(join(library, file), 'utf8'))
  const condition = strategy.entry.condition
  writeFileSync(join(out, file), JSON.stringify(condition, null, 2) + '\n')
  counts[file] = count(condition)
}
writeFileSync(join(out, 'counts.json'), JSON.stringify(counts, null, 2) + '\n')
console.log(counts)
