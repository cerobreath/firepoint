const HEADER_END = [13, 10, 13, 10] as const
const JPEG_START = [0xff, 0xd8] as const
const JPEG_END = [0xff, 0xd9] as const
const MAX_BUFFERED_BYTES = 8 * 1024 * 1024

const indexOf = (
  haystack: Uint8Array,
  needle: readonly number[],
  from = 0
): number => {
  outer: for (let i = from; i <= haystack.length - needle.length; i++) {
    for (let j = 0; j < needle.length; j++) {
      if (haystack[i + j] !== needle[j]) continue outer
    }
    return i
  }
  return -1
}

const contentLength = (headerBytes: Uint8Array): number | null => {
  const text = new TextDecoder("ascii").decode(headerBytes)
  const match = /content-length:\s*(\d+)/i.exec(text)
  return match ? Number(match[1]) : null
}

export class MjpegParser {
  private buffer = new Uint8Array(0)

  push(chunk: Uint8Array): Uint8Array[] {
    this.append(chunk)
    const frames: Uint8Array[] = []
    for (;;) {
      const frame = this.nextFrame()
      if (frame === null) break
      frames.push(frame)
    }
    if (this.buffer.length > MAX_BUFFERED_BYTES) this.buffer = new Uint8Array(0)
    return frames
  }

  private append(chunk: Uint8Array) {
    const merged = new Uint8Array(this.buffer.length + chunk.length)
    merged.set(this.buffer)
    merged.set(chunk, this.buffer.length)
    this.buffer = merged
  }

  private nextFrame(): Uint8Array | null {
    const headerEnd = indexOf(this.buffer, HEADER_END)
    const start = indexOf(this.buffer, JPEG_START)
    if (start === -1) return null
    if (headerEnd !== -1 && headerEnd < start) {
      const length = contentLength(this.buffer.subarray(0, headerEnd))
      const bodyStart = headerEnd + HEADER_END.length
      if (length !== null) {
        if (this.buffer.length < bodyStart + length) return null
        return this.take(bodyStart, bodyStart + length)
      }
    }
    const end = indexOf(this.buffer, JPEG_END, start + JPEG_START.length)
    if (end === -1) return null
    return this.take(start, end + JPEG_END.length)
  }

  private take(from: number, to: number): Uint8Array {
    const frame = this.buffer.slice(from, to)
    this.buffer = this.buffer.slice(to)
    return frame
  }
}
