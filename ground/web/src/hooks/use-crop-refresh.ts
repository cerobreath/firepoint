import { useCallback, useRef } from "react"

export const CROP_RETRY_WINDOW_MS = 60_000

export function useCropRefresh(refetch: () => unknown) {
  const lastRetryAt = useRef(new Map<string, number>())
  return useCallback(
    (evidenceId: string) => {
      const now = Date.now()
      const last = lastRetryAt.current.get(evidenceId)
      if (last !== undefined && now - last < CROP_RETRY_WINDOW_MS) return false
      lastRetryAt.current.set(evidenceId, now)
      void refetch()
      return true
    },
    [refetch]
  )
}
