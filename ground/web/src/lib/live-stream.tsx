import { type QueryKey, useQueryClient } from "@tanstack/react-query"
import {
  createContext,
  type ReactNode,
  useContext,
  useEffect,
  useMemo,
  useRef,
  useState,
} from "react"

import {
  type StreamEvent,
  type StreamPayloads,
  streamPayloadSchemas,
} from "@/types/stream"

import { useOperatorToken } from "./auth"
import { type EventStreamConnection, openEventStream } from "./event-stream"
import {
  reportStationReachable,
  useStationUnreachableSince,
} from "./station-reachability"
import {
  INVALIDATION_DEBOUNCE_MS,
  invalidationsFor,
} from "./stream-invalidation"

export type StreamState = "connecting" | "live" | "reconnecting"

export type LiveStreamStatus = {
  state: StreamState
  lastEventAt: number | null
  lostAt: number | null
}

type Listener<E extends StreamEvent> = (payload: StreamPayloads[E]) => void

export type StreamBus = {
  subscribe: <E extends StreamEvent>(
    event: E,
    listener: Listener<E>
  ) => () => void
  emit: <E extends StreamEvent>(event: E, payload: StreamPayloads[E]) => void
}

type ListenerRegistry = { [E in StreamEvent]: Set<Listener<E>> }

export function createStreamBus(): StreamBus {
  const registry: ListenerRegistry = {
    "evidence.ingested": new Set(),
    "candidate.updated": new Set(),
    "candidate.reviewed": new Set(),
    "candidate.passability": new Set(),
    "surface.updated": new Set(),
    "mc.updated": new Set(),
  }
  return {
    subscribe(event, listener) {
      const listeners = registry[event]
      listeners.add(listener)
      return () => {
        listeners.delete(listener)
      }
    },
    emit(event, payload) {
      registry[event].forEach((listener) => listener(payload))
    },
  }
}

const parsePayload = <E extends StreamEvent>(
  event: E,
  data: unknown
): StreamPayloads[E] | null => {
  const parsed = streamPayloadSchemas[event].safeParse(data)
  return parsed.success ? parsed.data : null
}

const dispatch = <E extends StreamEvent>(
  bus: StreamBus,
  event: E,
  data: unknown
): QueryKey[] => {
  const payload = parsePayload(event, data)
  if (payload) bus.emit(event, payload)
  return invalidationsFor(event, payload ?? {})
}

const INITIAL_STATUS: LiveStreamStatus = {
  state: "connecting",
  lastEventAt: null,
  lostAt: null,
}

const LiveStreamStatusContext = createContext<LiveStreamStatus>(INITIAL_STATUS)
const StreamBusContext = createContext<StreamBus>(createStreamBus())

export const useLiveStream = () => useContext(LiveStreamStatusContext)

export function useStreamEvent<E extends StreamEvent>(
  event: E,
  listener: Listener<E>
) {
  const bus = useContext(StreamBusContext)
  const latest = useRef(listener)
  useEffect(() => {
    latest.current = listener
  })
  useEffect(
    () => bus.subscribe(event, (payload) => latest.current(payload)),
    [bus, event]
  )
}

const keyId = (key: QueryKey) => JSON.stringify(key)

const withReachability = (
  status: LiveStreamStatus,
  unreachableSince: number | null
): LiveStreamStatus =>
  unreachableSince === null || status.state === "reconnecting"
    ? status
    : {
        ...status,
        state: "reconnecting",
        lostAt: status.lostAt ?? unreachableSince,
      }

export function LiveStreamProvider({ children }: { children: ReactNode }) {
  const queryClient = useQueryClient()
  const token = useOperatorToken()
  const bus = useMemo(() => createStreamBus(), [])
  const [status, setStatus] = useState<LiveStreamStatus>(INITIAL_STATUS)
  const unreachableSince = useStationUnreachableSince()
  const connection = useRef<EventStreamConnection | null>(null)
  const wasUnreachable = useRef(false)
  const openedSinceUnreachable = useRef(false)

  useEffect(() => {
    const unreachable = unreachableSince !== null
    if (unreachable) openedSinceUnreachable.current = false
    else if (wasUnreachable.current && !openedSinceUnreachable.current)
      connection.current?.reopen()
    wasUnreachable.current = unreachable
  }, [unreachableSince])

  useEffect(() => {
    const pending = new Map<string, QueryKey>()
    let timer: ReturnType<typeof setTimeout> | undefined
    const flush = () => {
      pending.forEach((queryKey) => queryClient.invalidateQueries({ queryKey }))
      pending.clear()
    }
    const stream = openEventStream({
      onOpen: () => {
        setStatus({ state: "live", lastEventAt: Date.now(), lostAt: null })
        openedSinceUnreachable.current = true
        reportStationReachable()
        queryClient.invalidateQueries()
      },
      onError: () =>
        setStatus((current) => ({
          ...current,
          state: "reconnecting",
          lostAt: current.lostAt ?? Date.now(),
        })),
      onEvent: (event, data) => {
        setStatus((current) => ({ ...current, lastEventAt: Date.now() }))
        dispatch(bus, event, data).forEach((queryKey) =>
          pending.set(keyId(queryKey), queryKey)
        )
        clearTimeout(timer)
        timer = setTimeout(flush, INVALIDATION_DEBOUNCE_MS)
      },
    })
    connection.current = stream
    return () => {
      clearTimeout(timer)
      connection.current = null
      stream.close()
    }
  }, [queryClient, token, bus])

  return (
    <StreamBusContext.Provider value={bus}>
      <LiveStreamStatusContext.Provider
        value={withReachability(status, unreachableSince)}
      >
        {children}
      </LiveStreamStatusContext.Provider>
    </StreamBusContext.Provider>
  )
}
