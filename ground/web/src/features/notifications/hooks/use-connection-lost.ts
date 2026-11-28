import { useEffect, useState } from "react"

import { useLiveStream } from "@/lib/live-stream"

export const CONNECTION_GRACE_MS = 5000

export function useConnectionLost() {
  const { state } = useLiveStream()
  const live = state === "live"
  const [graceElapsed, setGraceElapsed] = useState(false)

  useEffect(() => {
    if (live) return
    const timer = setTimeout(() => setGraceElapsed(true), CONNECTION_GRACE_MS)
    return () => {
      clearTimeout(timer)
      setGraceElapsed(false)
    }
  }, [live])

  return !live && graceElapsed
}
