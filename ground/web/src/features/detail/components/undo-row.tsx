import { m } from "framer-motion"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import { UNDO_WINDOW_MS } from "@/lib/motion"

import type { UndoWindow } from "../hooks/use-decision"

import { undoCountdown } from "./detail-motion"

type UndoRowProps = {
  undo: UndoWindow
  busy: boolean
  onUndo: () => void
}

export function UndoRow({ undo, busy, onUndo }: UndoRowProps) {
  const [startFraction] = useState(() =>
    Math.max(0, 1 - (Date.now() - undo.startedAt) / UNDO_WINDOW_MS)
  )
  return (
    <div className="flex flex-col gap-2">
      <div className="flex items-center justify-between">
        <p aria-live="polite" className="text-[15px] leading-5 text-text-1">
          Detection confirmed
        </p>
        <Button
          variant="ghost"
          aria-keyshortcuts="U"
          disabled={busy}
          onClick={onUndo}
          className="h-7 rounded-[2px] px-2 text-[15px] font-bold text-text-1 hover:bg-surface-3"
        >
          Undo
        </Button>
      </div>
      <div aria-hidden className="relative h-px bg-hairline">
        <m.div
          className="absolute inset-y-0 left-0 bg-primary"
          initial={{ width: `${startFraction * 100}%` }}
          animate={{ width: "0%" }}
          transition={undoCountdown(startFraction * UNDO_WINDOW_MS)}
        />
      </div>
    </div>
  )
}
