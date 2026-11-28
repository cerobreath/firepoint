import { useCallback, useEffect, useReducer } from "react"

import { useStreamEvent } from "@/lib/live-stream"

import {
  detectionBannerReducer,
  heldUntil,
  initialDetectionBannerState,
  isHighPriority,
} from "../utils/detection-banner-policy"

export function useDetectionBanner() {
  const [state, dispatch] = useReducer(
    detectionBannerReducer,
    initialDetectionBannerState
  )

  useStreamEvent("candidate.updated", (payload) => {
    if (payload.change === "retired") {
      dispatch({ type: "retired", key: payload.candidate_key })
      return
    }
    if (payload.change !== "created" || !isHighPriority(payload.rank)) return
    dispatch({
      type: "arrived",
      arrival: { key: payload.candidate_key, rank: payload.rank },
      at: Date.now(),
    })
  })

  const releaseAt = heldUntil(state)
  useEffect(() => {
    if (releaseAt === null) return
    const timer = setTimeout(
      () => dispatch({ type: "window-elapsed", at: Date.now() }),
      Math.max(0, releaseAt - Date.now())
    )
    return () => clearTimeout(timer)
  }, [releaseAt])

  const close = useCallback(() => dispatch({ type: "closed" }), [])

  return { shown: state.shown, close }
}
