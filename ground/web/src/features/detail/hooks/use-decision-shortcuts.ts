import { useKeyBindings } from "@/hooks/use-key-bindings"
import { KEYMAP } from "@/lib/keymap"
import type { Binding, Keys } from "@/lib/keys"

export type DecisionShortcuts = {
  onConfirm?: () => void
  onReject?: () => void
  onUndo?: () => void
  onCancel?: () => void
}

const bindingFor = (
  keys: Keys,
  handler: (() => void) | undefined,
  whileTyping = false
): Binding => ({
  keys,
  run: () => handler?.(),
  when: () => handler !== undefined,
  whileTyping,
})

export function useDecisionShortcuts(
  shortcuts: DecisionShortcuts,
  enabled: boolean
) {
  const { onConfirm, onReject, onUndo, onCancel } = shortcuts
  useKeyBindings(
    [
      bindingFor(KEYMAP.cancel, onCancel, true),
      bindingFor(KEYMAP.confirm, onConfirm),
      bindingFor(KEYMAP.reject, onReject),
      bindingFor(KEYMAP.undo, onUndo),
    ],
    enabled
  )
}
