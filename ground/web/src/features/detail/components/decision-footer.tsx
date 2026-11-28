import { AnimatePresence, m } from "framer-motion"

import { Button } from "@/components/ui/button"
import { Kbd } from "@/components/ui/kbd"
import { KEYMAP } from "@/lib/keymap"
import { keysLabel } from "@/lib/keys"
import type { CandidateDetailProperties } from "@/types/api"

import type { Decision } from "../hooks/use-decision"

import { stateChange } from "./detail-motion"
import { RejectForm } from "./reject-form"
import { UndoRow } from "./undo-row"

const ACCOUNTABILITY = "Decisions are logged under your name."

function Footnote() {
  return <p className="text-[13px] leading-4 text-text-2">{ACCOUNTABILITY}</p>
}

function DecisionButtons({ decision }: { decision: Decision }) {
  return (
    <div className="flex gap-2">
      <Button
        aria-keyshortcuts="C"
        disabled={!decision.canDecide}
        onClick={decision.confirm}
        className="h-9 flex-1 gap-2 rounded-[2px] bg-primary text-[15px] font-bold text-primary-foreground hover:bg-primary/90"
      >
        Confirm
        <Kbd
          aria-hidden
          className="h-[18px] min-w-[18px] rounded-[2px] border border-primary-foreground bg-transparent px-1 text-xs font-normal text-primary-foreground"
        >
          {keysLabel(KEYMAP.confirm)}
        </Kbd>
      </Button>
      <Button
        variant="ghost"
        aria-keyshortcuts="R"
        disabled={!decision.canDecide}
        onClick={decision.openReject}
        className="h-9 flex-1 gap-2 rounded-[2px] border border-hairline-strong text-[15px] font-bold text-text-1 hover:bg-surface-3"
      >
        Reject
        <Kbd
          aria-hidden
          className="h-[18px] min-w-[18px] rounded-[2px] border border-hairline-strong bg-transparent px-1 text-xs font-normal text-text-2"
        >
          {keysLabel(KEYMAP.reject)}
        </Kbd>
      </Button>
    </div>
  )
}

function ReopenButton({ decision }: { decision: Decision }) {
  return (
    <Button
      variant="ghost"
      disabled={decision.busy}
      onClick={decision.reopen}
      className="h-9 w-full rounded-[2px] border border-hairline-strong text-[15px] font-bold text-text-1 hover:bg-surface-3"
    >
      Reopen detection
    </Button>
  )
}

type FooterMode = "undo" | "rejecting" | "pending" | "decided"

const footerMode = (
  decision: Decision,
  candidate: CandidateDetailProperties
): FooterMode => {
  if (decision.undo) return "undo"
  if (candidate.status !== "pending_review") return "decided"
  return decision.rejecting ? "rejecting" : "pending"
}

type DecisionFooterProps = {
  decision: Decision
  candidate: CandidateDetailProperties
}

export function DecisionFooter({ decision, candidate }: DecisionFooterProps) {
  const mode = footerMode(decision, candidate)
  return (
    <footer
      aria-label="Decision"
      className="shrink-0 border-t border-hairline p-4"
    >
      <AnimatePresence mode="wait" initial={false}>
        <m.div
          key={mode}
          variants={stateChange}
          initial="initial"
          animate="animate"
          exit="exit"
          className="flex flex-col gap-3"
        >
          {mode === "undo" && decision.undo && (
            <UndoRow
              undo={decision.undo}
              busy={decision.busy}
              onUndo={decision.undoConfirm}
            />
          )}
          {mode === "rejecting" && (
            <RejectForm
              reason={decision.reason}
              note={decision.note}
              busy={decision.busy}
              onReasonChange={decision.setReason}
              onNoteChange={decision.setNote}
              onSubmit={decision.submitReject}
              onCancel={decision.cancelReject}
            />
          )}
          {mode === "pending" && <DecisionButtons decision={decision} />}
          {mode === "decided" && <ReopenButton decision={decision} />}
          {decision.failed && (
            <p
              aria-live="polite"
              className="text-[13px] leading-4 text-stale-label"
            >
              The decision was not saved. Try again.
            </p>
          )}
          {mode !== "undo" && <Footnote />}
        </m.div>
      </AnimatePresence>
    </footer>
  )
}

export function ReadOnlyFooter() {
  return (
    <footer className="shrink-0 border-t border-hairline px-4 py-4">
      <p className="text-[13px] leading-4 text-text-2">Read-only access</p>
    </footer>
  )
}
