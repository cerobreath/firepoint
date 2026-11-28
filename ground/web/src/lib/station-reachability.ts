import { useSyncExternalStore } from "react"

let unreachableSince: number | null = null
const listeners = new Set<() => void>()

const notify = () => listeners.forEach((listener) => listener())

export const reportStationUnreachable = () => {
  if (unreachableSince !== null) return
  unreachableSince = Date.now()
  notify()
}

export const reportStationReachable = () => {
  if (unreachableSince === null) return
  unreachableSince = null
  notify()
}

export const resetStationReachability = () => {
  unreachableSince = null
}

const subscribe = (listener: () => void) => {
  listeners.add(listener)
  return () => {
    listeners.delete(listener)
  }
}

export const getStationUnreachableSince = () => unreachableSince

export const useStationUnreachableSince = () =>
  useSyncExternalStore(
    subscribe,
    getStationUnreachableSince,
    getStationUnreachableSince
  )
