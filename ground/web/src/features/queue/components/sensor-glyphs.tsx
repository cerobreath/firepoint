import type { Sensor } from "@/types/api"
import {
  SENSOR_GLYPH_PATH,
  SENSOR_GLYPH_STROKE_ONLY,
  SENSOR_KIND_NAME,
  sensorKindsOf,
} from "@/utils/symbols"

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
