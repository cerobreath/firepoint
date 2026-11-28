import { MjpegParser } from "./mjpeg-parser"

export type MjpegStreamEnd = "ended" | "failed"

export async function readMjpegFrames(
  url: string,
  signal: AbortSignal,
  onFrame: (jpeg: Uint8Array) => void
): Promise<MjpegStreamEnd> {
  const parser = new MjpegParser()
  try {
    const response = await fetch(url, {
      signal,
      cache: "no-store",
      credentials: "same-origin",
    })
    if (!response.ok || !response.body) return "failed"
    const reader = response.body.getReader()
    for (;;) {
      const { value, done } = await reader.read()
      if (done) return "ended"
      const latest = parser.push(value).at(-1)
      if (latest) onFrame(latest)
    }
  } catch {
    return "failed"
  }
}
