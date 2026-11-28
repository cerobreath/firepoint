import { useEffect, useRef } from "react"

export type DecisionShortcuts = {
  onConfirm?: () => void
  onReject?: () => void
  onUndo?: () => void
  onCancel?: () => void
}

const isEditableTarget = (target: EventTarget | null) =>
  target instanceof HTMLElement &&
  (target.isContentEditable ||
    ["INPUT", "TEXTAREA", "SELECT"].includes(target.tagName))

const hasModifier = (event: KeyboardEvent) =>
  event.metaKey || event.ctrlKey || event.altKey

export function useDecisionShortcuts(
  shortcuts: DecisionShortcuts,
  enabled: boolean
) {
  const latest = useRef(shortcuts)
  useEffect(() => {
    latest.current = shortcuts
  })

  useEffect(() => {
    if (!enabled) return
    const onKeyDown = (event: KeyboardEvent) => {
      if (event.defaultPrevented || hasModifier(event) || event.repeat) return
      const { onConfirm, onReject, onUndo, onCancel } = latest.current
      if (event.key === "Escape") {
        if (!onCancel) return
        event.preventDefault()
        onCancel()
        return
      }
      if (isEditableTarget(event.target)) return
      const handler = {
        c: onConfirm,
        r: onReject,
        u: onUndo,
      }[event.key.toLowerCase()]
      if (!handler) return
      event.preventDefault()
      handler()
    }
    window.addEventListener("keydown", onKeyDown)
    return () => window.removeEventListener("keydown", onKeyDown)
  }, [enabled])
}
