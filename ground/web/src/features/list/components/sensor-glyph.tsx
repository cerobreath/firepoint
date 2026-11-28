import type { ReactNode } from "react"

import { cn } from "@/lib/utils"

import type { SensorFilter } from "../utils/list-params"

const SHAPES: Record<SensorFilter, ReactNode> = {
  radar: <rect x="2.5" y="2.5" width="7" height="7" fill="currentColor" />,
  optical: <path d="M6 2 10.2 9.5H1.8Z" fill="currentColor" />,
  thermal: <circle cx="6" cy="6" r="3.8" fill="currentColor" />,
  ground: (
    <path
      d="M6 1.5v9M1.5 6h9"
      fill="none"
      stroke="currentColor"
      strokeWidth="1.5"
    />
  ),
}

type SensorGlyphProps = {
  sensor: SensorFilter
  className?: string
}

export function SensorGlyph({ sensor, className }: SensorGlyphProps) {
  return (
    <svg
      aria-hidden
      viewBox="0 0 12 12"
      className={cn("size-3 shrink-0 text-text-2", className)}
    >
      {SHAPES[sensor]}
    </svg>
  )
}
