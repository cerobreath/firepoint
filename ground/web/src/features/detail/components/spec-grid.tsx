import { useState } from "react"

import { cn } from "@/lib/utils"
import type { CandidateDetailProperties } from "@/types/api"
import type { CoordinateFormat } from "@/utils/coordinates"

import { formatPosition, formatUncertainty } from "../utils/coordinates"

import { CoordinateFormatMenu } from "./coordinate-format-menu"

function scoreRange(mc: CandidateDetailProperties["mc"]) {
  if (mc?.score_p10 === undefined || mc.score_p90 === undefined) return null
  return `80% range ${Math.round(mc.score_p10)}–${Math.round(mc.score_p90)}`
}

function Spec({
  label,
  value,
  sub,
  className,
}: {
  label: string
  value: string
  sub?: string | null
  className?: string
}) {
  return (
    <div className={cn("flex flex-col gap-1 p-4", className)}>
      <dt className="text-[13px] leading-[17px] text-text-2">{label}</dt>
      <dd className="text-lg leading-6 text-text-1">{value}</dd>
      {sub && <dd className="text-xs leading-4 text-text-2">{sub}</dd>}
    </div>
  )
}

export function SpecGrid({
  candidate,
}: {
  candidate: CandidateDetailProperties
}) {
  const [format, setFormat] = useState<CoordinateFormat>("DD")
  return (
    <dl className="border-b border-hairline">
      <div className="grid grid-cols-2 border-b border-hairline">
        <Spec
          label="Score"
          value={String(Math.round(candidate.score))}
          sub={scoreRange(candidate.mc)}
        />
        <Spec
          label="Confidence"
          value={`${Math.round(candidate.confidence * 100)}%`}
          className="border-l border-hairline"
        />
      </div>
      <div className="flex flex-col gap-1 p-4">
        <div className="flex items-center justify-between">
          <dt className="text-[13px] leading-[17px] text-text-2">Location</dt>
          <CoordinateFormatMenu format={format} onFormatChange={setFormat} />
        </div>
        <dd className="flex items-baseline gap-2">
          <span className="text-lg leading-6 text-text-1">
            {formatPosition(candidate.centroid, format)}
          </span>
          <span className="text-xs leading-4 text-text-2">
            {formatUncertainty(candidate.position_uncertainty_m)}
          </span>
        </dd>
      </div>
    </dl>
  )
}
