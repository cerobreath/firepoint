const PROBE_ORIGIN = "https://return-to.invalid"
const SIGN_IN_PATH = "/sign-in"

const hasControlCharacter = (value: string) =>
  [...value].some((c) => c.charCodeAt(0) < 0x20 || c.charCodeAt(0) === 0x7f)

export function safeReturnTo(raw: string | null | undefined): string | null {
  if (!raw || !raw.startsWith("/") || hasControlCharacter(raw)) return null
  let url: URL
  try {
    url = new URL(raw, PROBE_ORIGIN)
  } catch {
    return null
  }
  if (url.origin !== PROBE_ORIGIN) return null
  if (
    url.pathname === SIGN_IN_PATH ||
    url.pathname.startsWith(`${SIGN_IN_PATH}/`)
  )
    return null
  return `${url.pathname}${url.search}${url.hash}`
}
