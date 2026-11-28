import { Button } from "@/components/ui/button"
import { useCandidate } from "@/lib/api/candidates/get-candidate"
import type { CandidateDetailProperties } from "@/types/api"

import { formatRank } from "../utils/labels"
import {
  actorName,
  formatReviewTime,
  latestReviewTo,
  parseRejectNote,
  STATUS_TEXT,
} from "../utils/review-status"

import { StatusSymbol } from "./glyphs"

type StatusLineProps = {
  candidate: CandidateDetailProperties
  now: number
  onSelectCandidate: (key: string) => void
}

function MergedLine({
  survivorKey,
  onSelectCandidate,
}: {
  survivorKey: string
  onSelectCandidate: (key: string) => void
}) {
  const survivor = useCandidate({ candidateKey: survivorKey })
  const rank = survivor.data?.properties.rank
  return (
    <p className="flex items-center gap-1 text-sm leading-[19px] text-text-1">
      Merged into
      <Button
        variant="link"
        className="h-auto p-0 text-sm leading-[19px] font-normal text-text-1 underline underline-offset-2"
        onClick={() => onSelectCandidate(survivorKey)}
      >
        {rank !== undefined ? formatRank(rank) : "the surviving detection"}
      </Button>
    </p>
  )
}

function decisionText(candidate: CandidateDetailProperties, now: number) {
  const decision = latestReviewTo(candidate.reviews, candidate.status)
  if (candidate.status === "pending_review" || !decision)
    return STATUS_TEXT[candidate.status]
  const by = `${STATUS_TEXT[candidate.status]} by ${actorName(decision.actor)}`
  return candidate.status === "rejected"
    ? `${by} · ${formatReviewTime(decision.at, now)}`
    : by
}

export function StatusLine({
  candidate,
  now,
  onSelectCandidate,
}: StatusLineProps) {
  if (!candidate.active && candidate.superseded_by)
    return (
      <MergedLine
        survivorKey={candidate.superseded_by}
        onSelectCandidate={onSelectCandidate}
      />
    )
  const rejection =
    candidate.status === "rejected"
      ? parseRejectNote(
          latestReviewTo(candidate.reviews, "rejected")?.note ?? null
        )
      : null
  return (
    <div className="flex flex-col gap-2">
      <p
        aria-label="Status"
        className="flex items-center gap-1.5 text-sm leading-[17px] text-text-1"
      >
        <StatusSymbol status={candidate.status} />
        {decisionText(candidate, now)}
      </p>
      {rejection && (
        <p className="text-sm leading-[17px] text-text-1">
          Reason: {rejection.reason}
          {rejection.detail && (
            <span className="text-text-2"> · {rejection.detail}</span>
          )}
        </p>
      )}
    </div>
  )
}
