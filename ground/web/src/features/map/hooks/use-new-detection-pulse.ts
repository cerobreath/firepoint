import { useCallback, useState } from "react"

import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { useStreamEvent } from "@/lib/live-stream"

export function useNewDetectionPulse() {
  const reduceMotion = useShouldReduceMotion()
  const [pulsing, setPulsing] = useState<ReadonlySet<string>>(new Set())

  useStreamEvent("candidate.updated", (payload) => {
    if (payload.change !== "created" || reduceMotion) return
    setPulsing((previous) => new Set(previous).add(payload.candidate_key))
  })

  const finishPulse = useCallback(
    (candidateKey: string) =>
      setPulsing((previous) => {
        if (!previous.has(candidateKey)) return previous
        const next = new Set(previous)
        next.delete(candidateKey)
        return next
      }),
    []
  )

  return { pulsing, finishPulse }
}
