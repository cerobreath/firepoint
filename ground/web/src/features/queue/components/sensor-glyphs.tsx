import { cn } from "@/lib/utils"
import type { AccessState, Sensor } from "@/types/api"
import {
  ACCESS_GLYPH_PATH,
  ACCESS_GLYPH_STROKE,
  ACCESS_STATE_NAME,
  ACCESS_STATE_SHORT,
} from "@/utils/passability"
import {
  SENSOR_GLYPH_PATH,
  SENSOR_GLYPH_STROKE_ONLY,
  SENSOR_KIND_NAME,
  sensorKindsOf,
} from "@/utils/symbols"

export function AccessTag({
  state,
  className,
}: {
  state: AccessState
  className?: string
}) {
  return (
    <span
      className={cn("flex shrink-0 items-center gap-1 text-text-2", className)}
    >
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

type SensorGlyphsProps = {
  sensors: Sensor[]
}

export function SensorGlyphs({ sensors }: SensorGlyphsProps) {
  const kinds = sensorKindsOf(sensors)
  return (
    <span className="flex shrink-0 items-center gap-1">
      <span className="sr-only">
        {kinds.map((kind) => SENSOR_KIND_NAME[kind]).join(", ")}
      </span>
      {kinds.map((kind) => (
        <svg
          key={kind}
          aria-hidden
          viewBox="0 0 12 12"
          className="size-3 shrink-0 text-text-2"
        >
          <path
            d={SENSOR_GLYPH_PATH[kind]}
            fill={SENSOR_GLYPH_STROKE_ONLY[kind] ? "none" : "currentColor"}
            stroke={SENSOR_GLYPH_STROKE_ONLY[kind] ? "currentColor" : "none"}
            strokeWidth={1.5}
          />
        </svg>
      ))}
    </span>
  )
}
