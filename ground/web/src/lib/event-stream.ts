import { env } from "@/config/env"
import { STREAM_EVENTS, type StreamEvent } from "@/types/stream"

import { getOperatorToken } from "./auth"

export type { StreamEvent }

export type StreamHandlers = {
  onOpen?: () => void
  onError?: () => void
  onEvent: (event: StreamEvent, data: unknown) => void
}

const parseData = (raw: unknown) => {
  if (typeof raw !== "string") return {}
  try {
    return JSON.parse(raw)
  } catch {
    return {}
  }
}

export function openEventStream(handlers: StreamHandlers): () => void {
  const token = getOperatorToken()
  const url = `${env.API_URL}/api/v1/stream${token ? `?access_token=${encodeURIComponent(token)}` : ""}`
  const source = new EventSource(url, { withCredentials: true })
  source.addEventListener("hello", () => handlers.onOpen?.())
  source.onerror = () => handlers.onError?.()
  for (const name of STREAM_EVENTS) {
    source.addEventListener(name, (message) =>
      handlers.onEvent(
        name,
        parseData(message instanceof MessageEvent ? message.data : undefined)
      )
    )
  }
  return () => source.close()
}
