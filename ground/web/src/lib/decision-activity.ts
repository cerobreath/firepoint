import { useEffect, useSyncExternalStore } from "react"

export const DECISION_ACTIVE_ATTRIBUTE = "data-decision-active"

const DECISION_ACTIVE_SELECTOR = `[${DECISION_ACTIVE_ATTRIBUTE}="true"]`

let openDecisions = 0
const listeners = new Set<() => void>()

const notify = () => listeners.forEach((listener) => listener())

const markedInDocument = () =>
  typeof document !== "undefined" &&
  document.querySelector(DECISION_ACTIVE_SELECTOR) !== null

export const isDecisionActive = () => openDecisions > 0 || markedInDocument()

export function beginDecision() {
  openDecisions += 1
  notify()
  let ended = false
  return () => {
    if (ended) return
    ended = true
    openDecisions -= 1
    notify()
  }
}

export function subscribeDecisionActivity(listener: () => void) {
  listeners.add(listener)
  const observer =
    typeof MutationObserver === "undefined" || typeof document === "undefined"
      ? null
      : new MutationObserver(listener)
  observer?.observe(document.body, {
    subtree: true,
    childList: true,
    attributeFilter: [DECISION_ACTIVE_ATTRIBUTE],
  })
  return () => {
    listeners.delete(listener)
    observer?.disconnect()
  }
}

export const useIsDecisionActive = () =>
  useSyncExternalStore(subscribeDecisionActivity, isDecisionActive, () => false)

export function useDecisionInProgress(active: boolean) {
  useEffect(() => (active ? beginDecision() : undefined), [active])
}
