import { useCallback, useReducer } from "react"

import { useStreamEvent } from "@/lib/live-stream"

import { recordDetection } from "../stores/notification-center"
import {
  detectionBannerReducer,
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
    const at = Date.now()
    recordDetection({
      candidateKey: payload.candidate_key,
      rank: payload.rank,
      at,
    })
    dispatch({
      type: "arrived",
      arrival: { key: payload.candidate_key, rank: payload.rank },
      at,
    })
  })

  const close = useCallback(() => dispatch({ type: "closed" }), [])

  return { shown: state.shown, close }
}
