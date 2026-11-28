import { renderHook } from "@testing-library/react"
import { afterEach, beforeEach, describe, expect, it, vi } from "vitest"

import { STREAM_STALL_MS, useMjpegCanvas } from "../use-mjpeg-canvas"

const frame = () => {
  const body = new Uint8Array(16)
  body.set([0xff, 0xd8], 0)
  body.set([0xff, 0xd9], 14)
  const header = new TextEncoder().encode(
    `--f\r\nContent-Type: image/jpeg\r\nContent-Length: ${body.length}\r\n\r\n`
  )
  const out = new Uint8Array(header.length + body.length)
  out.set(header)
  out.set(body, header.length)
  return out
}

const streamThatGoesSilent = () =>
  new ReadableStream<Uint8Array>({
    start(controller) {
      controller.enqueue(frame())
    },
  })

beforeEach(() => {
  vi.useFakeTimers()
  vi.spyOn(HTMLCanvasElement.prototype, "getContext").mockReturnValue({
    drawImage: vi.fn(),
  } as unknown as CanvasRenderingContext2D)
  vi.stubGlobal(
    "createImageBitmap",
    vi.fn(() => Promise.resolve({ width: 640, height: 512, close: vi.fn() }))
  )
  vi.stubGlobal(
    "fetch",
    vi.fn(() =>
      Promise.resolve(new Response(streamThatGoesSilent(), { status: 200 }))
    )
  )
})

afterEach(() => {
  vi.useRealTimers()
  vi.unstubAllGlobals()
  vi.restoreAllMocks()
})

describe("useMjpegCanvas", () => {
  it("reports the first complete frame and reconnects when the stream goes silent", async () => {
    const onFirstFrame = vi.fn()
    const onFailure = vi.fn()
    const { result } = renderHook(() =>
      useMjpegCanvas("/api/v1/devices/fp-edge-01/live.mjpg", {
        onFirstFrame,
        onFailure,
      })
    )
    result.current.current = document.createElement("canvas")
    await vi.advanceTimersByTimeAsync(10)
    expect(onFirstFrame).toHaveBeenCalledTimes(1)
    expect(onFailure).not.toHaveBeenCalled()
    await vi.advanceTimersByTimeAsync(STREAM_STALL_MS + 1500)
    expect(onFailure).toHaveBeenCalledTimes(1)
  })

  it("reports a failure when the stream cannot be opened", async () => {
    vi.stubGlobal(
      "fetch",
      vi.fn(() => Promise.resolve(new Response(null, { status: 502 })))
    )
    const onFailure = vi.fn()
    renderHook(() =>
      useMjpegCanvas("/live.mjpg", { onFirstFrame: vi.fn(), onFailure })
    )
    await vi.advanceTimersByTimeAsync(10)
    expect(onFailure).toHaveBeenCalledTimes(1)
  })
})
