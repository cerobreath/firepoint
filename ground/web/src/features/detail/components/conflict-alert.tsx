import { Alert } from "@/components/ui/alert"
import { Button } from "@/components/ui/button"
import { type CandidateDetailProperties, UNASSESSED } from "@/types/api"
import { ACCESS_STATE_NAME } from "@/utils/passability"

import { kindLabel } from "../utils/evidence-format"
import { actorName, latestReview, STATUS_TEXT } from "../utils/review-status"

import { StaleTriangle } from "./glyphs"

type Change = { id: string; text: string; at: string }

const clock = (iso: string) =>
  `${new Date(iso).toISOString().slice(11, 16)} UTC`

const SENSOR_PREFIX: Record<string, string> = {
  "sentinel-1": "Sentinel-1",
  "sentinel-2": "Sentinel-2",
  "sentinel-3": "Sentinel-3",
  "thermal-ground": "Ground node",
}

export function describeChanges(
  seen: CandidateDetailProperties,
  current: CandidateDetailProperties
): { newEvidence: Change[]; status: Change | null; access: Change | null } {
  const seenIds = new Set(seen.evidence.map((e) => e.evidence_id))
  const newEvidence = current.evidence
    .filter((e) => !seenIds.has(e.evidence_id))
    .sort((a, b) => b.observed_at.localeCompare(a.observed_at))
    .map((e) => ({
      id: e.evidence_id,
      text: `${SENSOR_PREFIX[e.sensor] ?? e.sensor} ${kindLabel(e).toLowerCase()}`,
      at: e.observed_at,
    }))
  const last = latestReview(current.reviews)
  const status =
    current.status !== seen.status && last
      ? {
          id: `${last.at}-${last.to_status}`,
          text: `${STATUS_TEXT[current.status]} by ${actorName(last.actor)}`,
          at: last.at,
        }
      : null
  const lastAccess = current.passability_history?.at(-1)
  const accessChanged =
    (current.passability ?? null) !== (seen.passability ?? null)
  const access =
    accessChanged && lastAccess
      ? {
          id: `${lastAccess.at}-access-${lastAccess.to_status}`,
          text: `Access marked ${ACCESS_STATE_NAME[current.passability ?? UNASSESSED].toLowerCase()} by ${actorName(lastAccess.actor)}`,
          at: lastAccess.at,
        }
      : null
  return { newEvidence, status, access }
}

type ConflictAlertProps = {
  seen: CandidateDetailProperties
  current: CandidateDetailProperties
  onReviewAgain: () => void
}

function ChangeLine({ change }: { change: Change }) {
  return (
    <li className="flex items-baseline gap-2">
      <span className="text-sm leading-[19px] text-text-1">{change.text}</span>
      <span className="text-[13px] leading-[18px] text-text-2">
        {clock(change.at)}
      </span>
    </li>
  )
}

export function ConflictAlert({
  seen,
  current,
  onReviewAgain,
}: ConflictAlertProps) {
  const { newEvidence, status, access } = describeChanges(seen, current)
  const changes = [...newEvidence, status, access].filter(
    (change): change is Change => change !== null
  )
  return (
    <Alert className="relative flex flex-col gap-3 rounded-[2px] border-hairline bg-transparent py-3 pr-3 pl-8 text-text-1">
      <span aria-hidden className="absolute inset-y-0 left-0 w-px bg-stale" />
      <StaleTriangle className="absolute top-4 left-3" />
      <div className="flex flex-col gap-0.5">
        <p className="text-sm leading-[19px]">
          This detection changed while you were reviewing.
          {newEvidence.length > 0 && " New evidence:"}
        </p>
        {changes.length > 0 && (
          <ul aria-label="What changed">
            {changes.map((change) => (
              <ChangeLine key={change.id} change={change} />
            ))}
          </ul>
        )}
      </div>
      <Button
        variant="ghost"
        onClick={onReviewAgain}
        className="h-8 w-[140px] rounded-[2px] border border-hairline-strong text-[15px] font-bold text-text-1 hover:bg-surface-3"
      >
        Review again
      </Button>
    </Alert>
  )
}
