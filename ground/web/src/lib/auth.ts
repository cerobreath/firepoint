import { useSyncExternalStore } from "react"

const KEY = "fp_operator_token"
const tokenListeners = new Set<() => void>()
const unauthorizedListeners = new Set<() => void>()

const read = (): string | null => {
  try {
    return window.localStorage.getItem(KEY)
  } catch {
    return null
  }
}

let current = typeof window === "undefined" ? null : read()

export const getOperatorToken = () => current

const persist = (token: string | null) => {
  try {
    if (token) window.localStorage.setItem(KEY, token)
    else window.localStorage.removeItem(KEY)
  } catch {
    return
  }
}

export const setOperatorToken = (token: string | null) => {
  current = token
  persist(token)
  tokenListeners.forEach((l) => l())
}

const subscribeToken = (l: () => void) => {
  tokenListeners.add(l)
  return () => tokenListeners.delete(l)
}

export const useOperatorToken = () =>
  useSyncExternalStore(subscribeToken, getOperatorToken, () => null)

export const onUnauthorized = (l: () => void) => {
  unauthorizedListeners.add(l)
  return () => {
    unauthorizedListeners.delete(l)
  }
}

export const reportUnauthorized = () =>
  unauthorizedListeners.forEach((l) => l())
