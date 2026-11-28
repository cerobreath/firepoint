import { ChevronDown } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import { cn } from "@/lib/utils"
import type { CandidateDetailProperties } from "@/types/api"

import {
  COORDINATE_FORMATS,
  type CoordinateFormat,
  formatPosition,
  formatUncertainty,
} from "../utils/coordinates"

const isCoordinateFormat = (value: string): value is CoordinateFormat =>
  COORDINATE_FORMATS.some((format) => format === value)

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

function CoordinateFormatMenu({
  format,
  onFormatChange,
}: {
  format: CoordinateFormat
  onFormatChange: (format: CoordinateFormat) => void
}) {
  return (
    <DropdownMenu>
      <DropdownMenuTrigger asChild>
        <Button
          variant="ghost"
          aria-label={`Coordinate format: ${format}`}
          className="h-[18px] gap-0.5 rounded-[2px] border border-hairline px-1.5 text-xs leading-4 font-normal text-text-1 hover:bg-surface-3"
        >
          {format}
          <ChevronDown className="size-3" strokeWidth={1.5} />
        </Button>
      </DropdownMenuTrigger>
      <DropdownMenuContent align="end" className="w-auto min-w-20">
        <DropdownMenuRadioGroup
          value={format}
          onValueChange={(value) => {
            if (isCoordinateFormat(value)) onFormatChange(value)
          }}
        >
          {COORDINATE_FORMATS.map((option) => (
            <DropdownMenuRadioItem key={option} value={option}>
              {option}
            </DropdownMenuRadioItem>
          ))}
        </DropdownMenuRadioGroup>
      </DropdownMenuContent>
    </DropdownMenu>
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
