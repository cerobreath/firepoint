import { useEffect, useRef } from "react"

import { readMjpegFrames } from "@/lib/mjpeg-stream"

export const STREAM_STALL_MS = 5000
const WATCHDOG_TICK_MS = 1000

export const canDecodeFramesOffscreen = () =>
  typeof createImageBitmap === "function" &&
  typeof ReadableStream === "function"

type Callbacks = { onFirstFrame: () => void; onFailure: () => void }

export function useMjpegCanvas(src: string, callbacks: Callbacks) {
  const canvasRef = useRef<HTMLCanvasElement>(null)
  const callbacksRef = useRef(callbacks)
  useEffect(() => {
    callbacksRef.current = callbacks
  })

  useEffect(() => {
    const abort = new AbortController()
    let lastFrameAt = Date.now()
    let shownFirst = false
    let failed = false
    let decoding = false
    let pending: Uint8Array | null = null

    const fail = () => {
      if (failed || abort.signal.aborted) return
      failed = true
      abort.abort()
      callbacksRef.current.onFailure()
    }

    const paint = (bitmap: ImageBitmap) => {
      const canvas = canvasRef.current
      if (canvas && !abort.signal.aborted) {
        if (canvas.width !== bitmap.width) canvas.width = bitmap.width
        if (canvas.height !== bitmap.height) canvas.height = bitmap.height
        canvas.getContext("2d")?.drawImage(bitmap, 0, 0)
        lastFrameAt = Date.now()
        if (!shownFirst) {
          shownFirst = true
          callbacksRef.current.onFirstFrame()
        }
      }
      bitmap.close()
    }

    const draw = async (jpeg: Uint8Array) => {
      decoding = true
      const bitmap = await createImageBitmap(
        new Blob([jpeg as BlobPart], { type: "image/jpeg" })
      ).catch(() => null)
      if (bitmap) paint(bitmap)
      decoding = false
      const next = pending
      pending = null
      if (next) void draw(next)
    }

    const watchdog = setInterval(() => {
      if (Date.now() - lastFrameAt > STREAM_STALL_MS) fail()
    }, WATCHDOG_TICK_MS)

    void readMjpegFrames(src, abort.signal, (jpeg) => {
      if (decoding) pending = jpeg
      else void draw(jpeg)
    }).then(fail)

    return () => {
      clearInterval(watchdog)
      abort.abort()
    }
  }, [src])

  return canvasRef
}
