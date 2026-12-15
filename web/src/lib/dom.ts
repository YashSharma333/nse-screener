/** Quotes text for use inside a CSS attribute selector. jsdom has no CSS.escape, so it has a fallback. */
export function escapeAttr(text: string): string {
  return typeof CSS === 'undefined' ? text.replace(/["\\]/g, '\\$&') : CSS.escape(text)
}
