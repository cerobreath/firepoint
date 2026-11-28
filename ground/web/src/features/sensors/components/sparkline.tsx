import { cn } from "@/lib/utils"

import { sparklinePoints, type TimeWindow } from "../utils/timeline"

const WIDTH = 100
const HEIGHT = 20

type SparklineProps = {
  values: readonly { at: number; value: number }[]
  window: TimeWindow
  min?: number
  max?: number
  className?: string
}

export function Sparkline({
  values,
  window,
  min,
  max,
  className,
}: SparklineProps) {
  if (values.length < 2) return <span aria-hidden className={className} />
  const numbers = values.map(({ value }) => value)
  const range = {
    min: min ?? Math.min(...numbers),
    max: max ?? Math.max(...numbers),
  }
  return (
    <svg
      aria-hidden
      viewBox={`0 0 ${WIDTH} ${HEIGHT}`}
      preserveAspectRatio="none"
      className={cn("h-5 text-text-2", className)}
    >
      <polyline
        points={sparklinePoints(values, window, range, {
          width: WIDTH,
          height: HEIGHT,
        })}
        fill="none"
        stroke="currentColor"
        strokeWidth="1.25"
        vectorEffect="non-scaling-stroke"
      />
    </svg>
  )
}
