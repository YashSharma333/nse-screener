/** "RSI Momentum + Trail!" -> "rsi-momentum-trail.json" (only a-z, 0-9 and dashes). */
export function jsonFileName(name: string): string {
  const slug = name
    .toLowerCase()
    .replace(/[^a-z0-9]+/g, '-')
    .replace(/^-+|-+$/g, '')
  return `${slug === '' ? 'scan' : slug}.json`
}

/** "RSI Momentum" + "2026-12-08" -> "rsi-momentum-2026-12-08.csv" (same slug rules as jsonFileName). */
export function csvFileName(name: string, day: string): string {
  const slug = jsonFileName(name).replace(/\.json$/, '')
  const safeDay = day.replace(/[^0-9-]/g, '')
  return `${slug}${safeDay === '' ? '' : `-${safeDay}`}.csv`
}

/** Saves text as a file through a temporary link; the object URL is revoked right after the click is handled. */
export function downloadText(fileName: string, text: string, type = 'application/json'): void {
  const url = URL.createObjectURL(new Blob([text], { type }))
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
