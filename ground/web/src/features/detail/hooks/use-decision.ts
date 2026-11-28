import { useCallback, useEffect, useState } from "react"

import {
  isReviewConflict,
  useReviewCandidate,
} from "@/lib/api/candidates/review-candidate"
import { UNDO_WINDOW_MS } from "@/lib/motion"
import type {
  CandidateDetailProperties,
  ReviewResult,
  ReviewStatus,
} from "@/types/api"

import { composeRejectNote, type RejectReason } from "../utils/review-status"

export type UndoWindow = {
  previous: ReviewStatus
  revision: number
  startedAt: number
}

export type Conflict = { seen: CandidateDetailProperties }

export const UNDO_NOTE = "Undo"

type UseDecisionOptions = {
  candidateKey: string
  candidate: CandidateDetailProperties
  refetch: () => unknown
}

export function useDecision({
  candidateKey,
  candidate,
  refetch,
}: UseDecisionOptions) {
  const review = useReviewCandidate()
  const [rejecting, setRejecting] = useState(false)
  const [reason, setReason] = useState<RejectReason | null>(null)
  const [note, setNote] = useState("")
  const [undo, setUndo] = useState<UndoWindow | null>(null)
  const [conflict, setConflict] = useState<Conflict | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!undo) return
    const remaining = undo.startedAt + UNDO_WINDOW_MS - Date.now()
    const timer = setTimeout(() => setUndo(null), Math.max(0, remaining))
    return () => clearTimeout(timer)
  }, [undo])

  const busy = review.isPending

  const send = useCallback(
    (
      status: ReviewStatus,
      reviewNote: string | null,
      expectedRevision: number,
      onDone: (result: ReviewResult) => void
    ) => {
      const seen = candidate
      setFailed(false)
      setConflict(null)
      review.mutate(
        {
          candidateKey,
          data: {
            status,
            note: reviewNote,
            expected_revision: expectedRevision,
          },
        },
        {
          onSuccess: onDone,
          onError: (error) => {
            if (isReviewConflict(error)) setConflict({ seen })
            else setFailed(true)
          },
        }
      )
    },
    [candidate, candidateKey, review]
  )

  const canDecide =
    !busy && !undo && candidate.active && candidate.status === "pending_review"

  const confirm = useCallback(() => {
    if (!canDecide || rejecting) return
    const previous = candidate.status
    send("confirmed", null, candidate.revision, (result) =>
      setUndo({ previous, revision: result.revision, startedAt: Date.now() })
    )
  }, [canDecide, rejecting, candidate.status, candidate.revision, send])

  const undoConfirm = useCallback(() => {
    if (!undo || busy) return
    send(undo.previous, UNDO_NOTE, undo.revision, () => setUndo(null))
  }, [undo, busy, send])

  const openReject = useCallback(() => {
    if (!canDecide) return
    setRejecting(true)
  }, [canDecide])

  const cancelReject = useCallback(() => {
    setRejecting(false)
    setReason(null)
    setNote("")
  }, [])

  const submitReject = useCallback(() => {
    if (!reason || busy) return
    send(
      "rejected",
      composeRejectNote(reason, note),
      candidate.revision,
      cancelReject
    )
  }, [reason, busy, note, candidate.revision, send, cancelReject])

  const reopen = useCallback(() => {
    if (busy || !candidate.active || candidate.status === "pending_review")
      return
    send("pending_review", null, candidate.revision, () => undefined)
  }, [busy, candidate.active, candidate.status, candidate.revision, send])

  const reviewAgain = useCallback(() => {
    setConflict(null)
    refetch()
  }, [refetch])

  return {
    busy,
    canDecide,
    rejecting,
    reason,
    setReason,
    note,
    setNote,
    undo,
    conflict,
    failed,
    confirm,
    undoConfirm,
    openReject,
    cancelReject,
    submitReject,
    reopen,
    reviewAgain,
  }
}

export type Decision = ReturnType<typeof useDecision>
