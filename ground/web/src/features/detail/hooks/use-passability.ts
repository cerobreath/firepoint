import { useCallback, useEffect, useState } from "react"

import { isReviewConflict } from "@/lib/api/candidates/review-candidate"
import { useReviewPassability } from "@/lib/api/candidates/review-passability"
import { UNDO_WINDOW_MS } from "@/lib/motion"
import type {
  CandidateDetailProperties,
  Passability,
  PassabilityResult,
} from "@/types/api"

import { type Conflict, UNDO_NOTE } from "./use-decision"

export type PassabilityUndo = {
  previous: Passability | null
  chosen: Passability
  revision: number
  startedAt: number
}

type UsePassabilityOptions = {
  candidateKey: string
  candidate: CandidateDetailProperties
  refetch: () => unknown
}

export function usePassability({
  candidateKey,
  candidate,
  refetch,
}: UsePassabilityOptions) {
  const mutation = useReviewPassability()
  const [note, setNote] = useState("")
  const [undo, setUndo] = useState<PassabilityUndo | null>(null)
  const [conflict, setConflict] = useState<Conflict | null>(null)
  const [failed, setFailed] = useState(false)

  useEffect(() => {
    if (!undo) return
    const remaining = undo.startedAt + UNDO_WINDOW_MS - Date.now()
    const timer = setTimeout(() => setUndo(null), Math.max(0, remaining))
    return () => clearTimeout(timer)
  }, [undo])

  const busy = mutation.isPending
  const current = candidate.passability ?? null
  const canAssess = !busy && candidate.active

  const send = useCallback(
    (
      passability: Passability | null,
      assessmentNote: string | null,
      expectedRevision: number,
      onDone: (result: PassabilityResult) => void
    ) => {
      const seen = candidate
      setFailed(false)
      setConflict(null)
      mutation.mutate(
        {
          candidateKey,
          data: {
            passability,
            note: assessmentNote,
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
    [candidate, candidateKey, mutation]
  )

  const choose = useCallback(
    (chosen: Passability) => {
      if (!canAssess || chosen === current) return
      const previous = current
      send(chosen, note.trim() || null, candidate.revision, (result) => {
        setNote("")
        setUndo({
          previous,
          chosen,
          revision: result.revision,
          startedAt: Date.now(),
        })
      })
    },
    [canAssess, current, note, candidate.revision, send]
  )

  const undoChoice = useCallback(() => {
    if (!undo || busy) return
    send(undo.previous, UNDO_NOTE, undo.revision, () => setUndo(null))
  }, [undo, busy, send])

  const reviewAgain = useCallback(() => {
    setConflict(null)
    refetch()
  }, [refetch])

  return {
    busy,
    canAssess,
    current,
    note,
    setNote,
    undo,
    conflict,
    failed,
    choose,
    undoChoice,
    reviewAgain,
  }
}

export type PassabilityAssessment = ReturnType<typeof usePassability>
