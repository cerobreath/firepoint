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

export const STREAM_REOPEN_DELAY_MS = 3000

export type EventStreamConnection = {
  close: () => void
  reopen: () => void
}

export function openEventStream(
  handlers: StreamHandlers
): EventStreamConnection {
  const token = getOperatorToken()
  const url = `${env.API_URL}/api/v1/stream${token ? `?access_token=${encodeURIComponent(token)}` : ""}`
  let source: EventSource | null = null
  let reopenTimer: ReturnType<typeof setTimeout> | undefined

  const disconnect = () => {
    clearTimeout(reopenTimer)
    source?.close()
    source = null
  }

  const connect = () => {
    const current = new EventSource(url, { withCredentials: true })
    source = current
    current.addEventListener("hello", () => handlers.onOpen?.())
    current.onerror = () => {
      handlers.onError?.()
      if (current.readyState !== EventSource.CLOSED) return
      disconnect()
      reopenTimer = setTimeout(connect, STREAM_REOPEN_DELAY_MS)
    }
    for (const name of STREAM_EVENTS) {
      current.addEventListener(name, (message) =>
        handlers.onEvent(
          name,
          parseData(message instanceof MessageEvent ? message.data : undefined)
        )
      )
    }
  }

  connect()
  return {
    close: disconnect,
    reopen: () => {
      disconnect()
      connect()
    },
  }
}
