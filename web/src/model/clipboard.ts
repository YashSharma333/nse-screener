// Copying and pasting rules between groups (and between tabs, through the system clipboard).
// Clipboard text is untrusted: it is parsed, shape-checked and copied; it is never rendered, and
// every refusal is a fixed message that does not repeat the text.
import { isTrueFalse, parseTree, type Node } from './tree'

export type PasteResult = { ok: true; node: Node } | { ok: false; message: string }

const WRAPPER = 'rule'
const VERSION = 1
/** Longer text is not a rule from this app (300 parts stay far below this). */
const MAX_TEXT_LENGTH = 200_000

const NOT_OURS = 'That is not a rule from this app.'

/** Used when the Clipboard API is missing or refuses: the last copied text. */
let memory = ''

export function __resetClipboardForTests(): void {
  memory = ''
}

/** Copies a rule or group as `{"nse":"rule","version":1,"node":…}`; never throws. */
export async function copyNode(node: Node): Promise<void> {
  memory = JSON.stringify({ nse: WRAPPER, version: VERSION, node })
  try {
    await navigator.clipboard.writeText(memory)
  } catch {
    // no Clipboard API, or permission refused: the in-memory slot still serves this page
  }
}

/** True when the text is our wrapper (so it was copied from this app, maybe in another tab). */
function isWrapper(text: string): boolean {
  if (text.length > MAX_TEXT_LENGTH) return false
  try {
    const json: unknown = JSON.parse(text)
    return typeof json === 'object' && json !== null && 'nse' in json
  } catch {
    return false
  }
}

/** True when the text is a rule or a group the app would accept (a bare one copied from a JSON view). */
function isBareRule(text: string): boolean {
  if (text.length > MAX_TEXT_LENGTH) return false
  try {
    const parsed = parseTree(JSON.parse(text))
    return parsed.ok && isTrueFalse(parsed.tree)
  } catch {
    return false
  }
}

/**
 * Which text to paste: the system clipboard when it holds one of our wrappers or a valid bare rule; otherwise the rule
 * copied earlier in this page session (so copying a word elsewhere does not break "Paste"), and
 * only when there is none, whatever the system clipboard holds (a bare node is accepted, anything
 * else gets a fixed refusal).
 */
async function readText(): Promise<string> {
  let system = ''
  try {
    system = await navigator.clipboard.readText()
  } catch {
    // reading refused or unavailable: fall through to the in-memory slot
  }
  if (isWrapper(system) || isBareRule(system)) return system
  return memory !== '' ? memory : system
}

/** The rule on the clipboard: our wrapper or a bare node, shape-checked, true/false parts only. */
export async function pasteNode(): Promise<PasteResult> {
  const text = await readText()
  if (text === '') return { ok: false, message: 'There is nothing to paste yet.' }
  if (text.length > MAX_TEXT_LENGTH) return { ok: false, message: NOT_OURS }
  let json: unknown
  try {
    json = JSON.parse(text)
  } catch {
    return { ok: false, message: NOT_OURS }
  }
  let candidate: unknown = json
  if (typeof json === 'object' && json !== null && 'nse' in json) {
    const wrapper = json as { nse: unknown; version?: unknown; node?: unknown }
    if (wrapper.nse !== WRAPPER || !('node' in wrapper)) return { ok: false, message: NOT_OURS }
    if (
      typeof wrapper.version === 'number' &&
      Number.isInteger(wrapper.version) &&
      wrapper.version > VERSION
    ) {
      return { ok: false, message: 'That rule is from a newer version of this app.' }
    }
    if (wrapper.version !== VERSION) return { ok: false, message: NOT_OURS }
    candidate = wrapper.node
  }
  // parseTree accepts any part at the root, so a valid number or price still needs the kind check
  const parsed = parseTree(candidate)
  if (!parsed.ok) return { ok: false, message: NOT_OURS }
  if (!isTrueFalse(parsed.tree)) {
    return { ok: false, message: 'Only rules and groups can be pasted here.' }
  }
  return { ok: true, node: parsed.tree }
}
