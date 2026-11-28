import { useId } from "react"

import { Textarea } from "@/components/ui/textarea"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import { cn } from "@/lib/utils"
import {
  type AccessState,
  type CandidateDetailProperties,
  type Passability,
  UNASSESSED,
} from "@/types/api"
import {
  ACCESS_GLYPH_PATH,
  ACCESS_GLYPH_STROKE,
  ACCESS_STATE_NAME,
  isAccessObstruction,
  PASSABILITY_ORDER,
} from "@/utils/passability"

import type { PassabilityAssessment } from "../hooks/use-passability"
import { accessSite, accessSummary, isGround } from "../utils/evidence-format"
import { actorName, formatReviewTime } from "../utils/review-status"

import { UndoRow } from "./undo-row"

const NOTE_MAX = 2000

export const SATELLITE_CONTEXT_TEXT =
  "Satellite change near this corridor. Context only: satellites cannot show whether the route is passable."

const isPassability = (value: string): value is Passability =>
  PASSABILITY_ORDER.some((option) => option === value)

export function AccessGlyph({
  state,
  className,
}: {
  state: AccessState
  className?: string
}) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 12 12"
      className={cn("size-3 shrink-0", className)}
    >
      <path
        d={ACCESS_GLYPH_PATH[state]}
        fill="none"
        className={ACCESS_GLYPH_STROKE[state]}
        strokeWidth={1.5}
        strokeLinecap="round"
      />
    </svg>
  )
}

function LatestAssessment({
  candidate,
  now,
}: {
  candidate: CandidateDetailProperties
  now: number
}) {
  const state = candidate.passability ?? UNASSESSED
  const latest = candidate.passability_history?.at(-1)
  return (
    <p className="flex items-center gap-1.5 text-sm leading-[19px] text-text-1">
      <AccessGlyph state={state} />
      <span>{ACCESS_STATE_NAME[state]}</span>
      {latest && latest.to_status === state && (
        <span className="text-[13px] text-text-2">
          · {actorName(latest.actor)} · {formatReviewTime(latest.at, now)}
        </span>
      )}
    </p>
  )
}

type AccessSectionProps = {
  candidate: CandidateDetailProperties
  assessment: PassabilityAssessment
  editable: boolean
  now: number
}

export function AccessSection({
  candidate,
  assessment,
  editable,
  now,
}: AccessSectionProps) {
  const titleId = useId()
  const obstructions = candidate.evidence.filter(isAccessObstruction)
  const lead = obstructions.at(-1)
  if (!lead) return null
  const site = accessSite(lead)
  const satelliteContext = candidate.evidence.some((item) => !isGround(item))
  const { undo } = assessment
  return (
    <section
      aria-labelledby={titleId}
      className="flex flex-col gap-3 border-b border-hairline px-4 pt-3 pb-4"
    >
      <h3
        id={titleId}
        className="text-[15px] leading-[21px] font-bold text-text-1"
      >
        Access route
      </h3>
      <div className="flex flex-col gap-0.5">
        <p className="text-sm leading-[19px] text-text-1">
          {accessSummary(lead)}
        </p>
        {site && (
          <p className="text-[13px] leading-[18px] text-text-2">
            Serves {site.name}
          </p>
        )}
      </div>
      {satelliteContext && (
        <p className="text-[13px] leading-[18px] text-text-2">
          {SATELLITE_CONTEXT_TEXT}
        </p>
      )}
      <LatestAssessment candidate={candidate} now={now} />
      {editable && undo && (
        <UndoRow
          key={undo.startedAt}
          startedAt={undo.startedAt}
          busy={assessment.busy}
          onUndo={assessment.undoChoice}
          label={`Marked ${ACCESS_STATE_NAME[undo.chosen].toLowerCase()}`}
        />
      )}
      {editable && !undo && (
        <>
          <ToggleGroup
            type="single"
            aria-label="Passability"
            spacing={2}
            value={assessment.current ?? ""}
            disabled={!assessment.canAssess}
            onValueChange={(value) => {
              if (isPassability(value)) assessment.choose(value)
            }}
            className="w-full flex-wrap gap-x-2 gap-y-2"
          >
            {PASSABILITY_ORDER.map((option) => (
              <ToggleGroupItem
                key={option}
                value={option}
                className="h-8 gap-1.5 rounded-[2px] border border-hairline px-3 text-sm leading-[18px] font-normal text-text-2 hover:bg-surface-3 hover:text-text-1 data-[state=on]:border-hairline-strong data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
              >
                <AccessGlyph state={option} />
                {ACCESS_STATE_NAME[option]}
              </ToggleGroupItem>
            ))}
          </ToggleGroup>
          <Textarea
            aria-label="Access note"
            placeholder="Add a note to the next assessment (optional)"
            value={assessment.note}
            maxLength={NOTE_MAX}
            onChange={(event) => assessment.setNote(event.target.value)}
            className="h-[56px] min-h-[56px] resize-none rounded-[2px] border-hairline bg-surface-2 px-3 py-2 text-sm leading-[19px] text-text-1 placeholder:text-text-2 md:text-sm dark:bg-surface-2"
          />
        </>
      )}
      {assessment.failed && (
        <p
          aria-live="polite"
          className="text-[13px] leading-4 text-stale-label"
        >
          The assessment was not saved. Try again.
        </p>
      )}
    </section>
  )
}
