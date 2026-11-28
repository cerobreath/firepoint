import { describe, expect, it } from "vitest"

import { MjpegParser } from "../mjpeg-parser"

const ascii = (text: string) => new TextEncoder().encode(text)
const jpeg = (fill: number, size = 32) => {
  const body = new Uint8Array(size).fill(fill)
  body.set([0xff, 0xd8], 0)
  body.set([0xff, 0xd9], size - 2)
  return body
}
const part = (frame: Uint8Array, withLength = true) => {
  const header = ascii(
    `--f\r\nContent-Type: image/jpeg\r\n${withLength ? `Content-Length: ${frame.length}\r\n` : ""}\r\n`
  )
  const out = new Uint8Array(header.length + frame.length + 2)
  out.set(header)
  out.set(frame, header.length)
  out.set(ascii("\r\n"), header.length + frame.length)
  return out
}
const concat = (...chunks: Uint8Array[]) => {
  const out = new Uint8Array(chunks.reduce((n, c) => n + c.length, 0))
  let offset = 0
  for (const chunk of chunks) {
    out.set(chunk, offset)
    offset += chunk.length
  }
  return out
}

describe("MjpegParser", () => {
  it("emits nothing until a frame is complete, then the whole frame", () => {
    const parser = new MjpegParser()
    const stream = part(jpeg(7))
    expect(parser.push(stream.subarray(0, 40))).toEqual([])
    const frames = parser.push(stream.subarray(40))
    expect(frames).toHaveLength(1)
    expect(Array.from(frames[0])).toEqual(Array.from(jpeg(7)))
  })

  it("splits several parts delivered in one chunk", () => {
    const parser = new MjpegParser()
    const frames = parser.push(concat(part(jpeg(1)), part(jpeg(2)), part(jpeg(3))))
    expect(frames.map((f) => f[5])).toEqual([1, 2, 3])
  })

  it("trusts Content-Length even when the body contains an end marker", () => {
    const parser = new MjpegParser()
    const tricky = jpeg(9, 40)
    tricky.set([0xff, 0xd9], 10)
    const frames = parser.push(part(tricky))
    expect(frames).toHaveLength(1)
    expect(frames[0]).toHaveLength(40)
  })

  it("falls back to JPEG markers when parts carry no Content-Length", () => {
    const parser = new MjpegParser()
    const frames = parser.push(concat(part(jpeg(4), false), part(jpeg(5), false)))
    expect(frames.map((f) => f[5])).toEqual([4, 5])
  })
})
