import { env } from "@/config/env"

import { getOperatorToken } from "./auth"

export type StreamEvent =
  | "evidence.ingested"
  | "candidate.updated"
  | "candidate.reviewed"
  | "surface.updated"
  | "mc.updated"

export type StreamHandlers = {
  onOpen?: () => void
  onError?: () => void
  onEvent: (event: StreamEvent, data: Record<string, unknown>) => void
}

const EVENTS: StreamEvent[] = [
  "evidence.ingested",
  "candidate.updated",
  "candidate.reviewed",
  "surface.updated",
  "mc.updated",
]

export function openEventStream(handlers: StreamHandlers): () => void {
  const token = getOperatorToken()
  const url = `${env.API_URL}/api/v1/stream${token ? `?access_token=${encodeURIComponent(token)}` : ""}`
  const es = new EventSource(url, { withCredentials: true })
  es.addEventListener("hello", () => handlers.onOpen?.())
  es.onerror = () => handlers.onError?.()
  for (const name of EVENTS) {
    es.addEventListener(name, (m) => {
      try {
        handlers.onEvent(name, JSON.parse((m as MessageEvent).data))
      } catch {
        handlers.onEvent(name, {})
      }
    })
  }
  return () => es.close()
}
