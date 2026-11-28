import { useEffect, useState } from "react"

export const SKELETON_DELAY_MS = 1000

export function useDelayedFlag(active: boolean, delayMs = SKELETON_DELAY_MS) {
  const [elapsed, setElapsed] = useState(false)
  useEffect(() => {
    if (!active) return
    const timer = setTimeout(() => setElapsed(true), delayMs)
    return () => {
      clearTimeout(timer)
      setElapsed(false)
    }
  }, [active, delayMs])
  return active && elapsed
}
