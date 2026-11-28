import type { ReactNode } from "react"

import { cn } from "@/lib/utils"
import type { AccessState, ReviewStatus } from "@/types/api"
import {
  ACCESS_GLYPH_PATH,
  ACCESS_GLYPH_STROKE,
  ACCESS_STATE_NAME,
  ACCESS_STATE_SHORT,
} from "@/utils/passability"

const SHAPES: Record<ReviewStatus, ReactNode> = {
  pending_review: (
    <path
      d="M7 7A5 5 0 1 1 17 7 5 5 0 1 1 17 17 5 5 0 1 1 7 17 5 5 0 1 1 7 7Z"
      fill="none"
      stroke="currentColor"
      strokeWidth="2.5"
    />
  ),
  confirmed: <path d="M12 2.5 21.5 12 12 21.5 2.5 12Z" fill="currentColor" />,
  rejected: (
    <circle
      cx="12"
      cy="12"
      r="8"
      fill="none"
      stroke="currentColor"
      strokeWidth="3"
    />
  ),
}

const COLOR: Record<ReviewStatus, string> = {
  pending_review: "text-status-pending",
  confirmed: "text-status-confirmed",
  rejected: "text-status-rejected",
}

export function AccessTag({ state }: { state: AccessState }) {
  return (
    <span className="flex shrink-0 items-center gap-1 text-[13px] leading-4 font-normal text-text-2">
      <svg aria-hidden viewBox="0 0 12 12" className="size-3 shrink-0">
        <path
          d={ACCESS_GLYPH_PATH[state]}
          fill="none"
          className={ACCESS_GLYPH_STROKE[state]}
          strokeWidth={1.5}
          strokeLinecap="round"
        />
      </svg>
      <span className="sr-only">Access route: {ACCESS_STATE_NAME[state]}</span>
      <span aria-hidden>{ACCESS_STATE_SHORT[state]}</span>
    </span>
  )
}

export function StatusGlyph({ status }: { status: ReviewStatus }) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 24 24"
      className={cn("size-3 shrink-0", COLOR[status])}
    >
      {SHAPES[status]}
    </svg>
  )
}
