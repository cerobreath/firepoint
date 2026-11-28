import { cn } from "@/lib/utils"
import type { ReviewStatus } from "@/types/api"

import type { SensorLane } from "../utils/evidence-format"

type GlyphProps = { className?: string }

export function SensorGlyph({
  lane,
  className,
}: GlyphProps & { lane: SensorLane }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 12 12"
      className={cn("size-3.5 shrink-0 text-text-1", className)}
    >
      {lane === "radar" && (
        <rect x="2.5" y="2.5" width="7" height="7" fill="currentColor" />
      )}
      {lane === "optical" && (
        <path d="M6 2 10.2 9.5H1.8Z" fill="currentColor" />
      )}
      {lane === "thermal" && (
        <circle cx="6" cy="6" r="3.8" fill="currentColor" />
      )}
      {lane === "ground" && (
        <path
          d="M6 1.5v9M1.5 6h9"
          stroke="currentColor"
          strokeWidth="1.5"
          fill="none"
        />
      )}
    </svg>
  )
}

const QUATREFOIL =
  "M7 7A5 5 0 1 1 17 7 5 5 0 1 1 17 17 5 5 0 1 1 7 17 5 5 0 1 1 7 7Z"
const DIAMOND = "M12 2.5 21.5 12 12 21.5 2.5 12Z"

export function StatusSymbol({
  status,
  className,
}: GlyphProps & { status: ReviewStatus }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={cn("size-3 shrink-0", className)}
    >
      {status === "pending_review" && (
        <path
          d={QUATREFOIL}
          fill="none"
          strokeWidth="3"
          className="stroke-status-pending"
        />
      )}
      {status === "confirmed" && (
        <path d={DIAMOND} className="fill-status-confirmed" />
      )}
      {status === "rejected" && (
        <circle
          cx="12"
          cy="12"
          r="8"
          fill="none"
          strokeWidth="3"
          className="stroke-status-rejected"
        />
      )}
    </svg>
  )
}

export function StaleTriangle({ className }: GlyphProps) {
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
