/** "RSI Momentum + Trail!" -> "rsi-momentum-trail.json" (only a-z, 0-9 and dashes). */
export function jsonFileName(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return `${slug === '' ? 'scan' : slug}.json`
}

/** Saves text as a file through a temporary link; the object URL is revoked right after the click is handled. */
export function downloadText(fileName: string, text: string): void {
  const url = URL.createObjectURL(new Blob([text], { type: 'application/json' }))
  const link = document.createElement('a')
  link.href = url
  link.download = fileName
  document.body.appendChild(link)
  link.click()
  link.remove()
  // some browsers start the download after click() returns, so release the URL a moment later
  setTimeout(() => {
    URL.revokeObjectURL(url)
  }, 0)
}
