import { cn } from "@/lib/utils"
import type { SatelliteSensor } from "@/types/api"

import type { StateReading } from "../utils/sensor-format"

const GLYPH_CLASS = "size-3 shrink-0 text-text-2"

export function FeedGlyph({ sensor }: { sensor: SatelliteSensor }) {
  return (
    <svg aria-hidden viewBox="0 0 12 12" className={GLYPH_CLASS}>
      {sensor === "sentinel-1" && (
        <rect x="2.5" y="2.5" width="7" height="7" fill="currentColor" />
      )}
      {sensor === "sentinel-2" && (
        <path d="M6 2 10.2 9.5H1.8Z" fill="currentColor" />
      )}
      {sensor === "sentinel-3" && (
        <circle cx="6" cy="6" r="3.8" fill="currentColor" />
      )}
    </svg>
  )
}

export function GroundNodeGlyph() {
  return (
    <svg aria-hidden viewBox="0 0 12 12" className={GLYPH_CLASS}>
      <path d="M6 1.5v9M1.5 6h9" stroke="currentColor" strokeWidth="1.5" />
    </svg>
  )
}

export function StaleTriangle({ className }: { className?: string }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 12 12"
      className={cn("size-3 shrink-0 text-stale", className)}
    >
      <path d="M6 1.5 11 10.5H1Z" fill="currentColor" />
    </svg>
  )
}

export function ReadingValue({
  reading,
  normalClassName,
}: {
  reading: StateReading
  normalClassName?: string
}) {
  if (!reading.abnormal)
    return <span className={normalClassName}>{reading.text}</span>
  return (
    <span className="inline-flex items-center gap-1.5 text-stale-label">
      <StaleTriangle />
      {reading.text}
    </span>
  )
}

export function StateText({ reading }: { reading: StateReading }) {
  return <ReadingValue reading={reading} normalClassName="text-text-2" />
}
