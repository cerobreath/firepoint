export const OBJECT_URL_LIFETIME_MS = 1000

export function downloadFile(file: Blob, filename: string) {
  const href = URL.createObjectURL(file)
  const link = document.createElement("a")
  link.href = href
  link.download = filename
  link.rel = "noopener"
  document.body.append(link)
  link.click()
  link.remove()
  setTimeout(() => URL.revokeObjectURL(href), OBJECT_URL_LIFETIME_MS)
}
