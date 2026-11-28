import { useSyncExternalStore } from "react"

const KEY = "fp_operator_token"
const listeners = new Set<() => void>()

const read = (): string | null => {
  try {
    return window.localStorage.getItem(KEY)
  } catch {
    return null
  }
}

let current = typeof window === "undefined" ? null : read()

export const getOperatorToken = () => current

export const setOperatorToken = (token: string | null) => {
  current = token
  try {
    if (token) window.localStorage.setItem(KEY, token)
    else window.localStorage.removeItem(KEY)
  } catch {
  }
  listeners.forEach((l) => l())
}

const subscribe = (l: () => void) => {
  listeners.add(l)
  return () => listeners.delete(l)
}

export const useOperatorToken = () =>
  useSyncExternalStore(subscribe, getOperatorToken, () => null)
