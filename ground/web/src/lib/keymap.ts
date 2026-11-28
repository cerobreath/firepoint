import type { Keys } from "./keys"

export const KEYMAP = {
  focusSearch: { key: "/", shift: "either" },
  leaveField: { key: "Escape" },
  submitField: { key: "Enter" },
  confirm: { key: "c" },
  reject: { key: "r" },
  undo: { key: "u" },
  cancel: { key: "Escape" },
  selectNext: { key: "ArrowDown", repeats: true },
  selectPrevious: { key: "ArrowUp", repeats: true },
  openRow: [{ key: "Enter" }, { key: " " }],
  closePane: { key: "Escape" },
  fullScreen: { key: "f" },
  pauseLive: { key: " " },
  snapshot: { key: "s" },
} as const satisfies Record<string, Keys>

export type KeymapAction = keyof typeof KEYMAP
