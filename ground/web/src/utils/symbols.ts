import type { ReviewStatus, Sensor } from "@/types/api"

export const STATUS_SYMBOL_PATH: Record<ReviewStatus, string> = {
  pending_review:
    "M7 7A5 5 0 1 1 17 7 5 5 0 1 1 17 17 5 5 0 1 1 7 17 5 5 0 1 1 7 7Z",
  confirmed: "M12 2.5 21.5 12 12 21.5 2.5 12Z",
  rejected: "M12 4a8 8 0 1 1 0 16 8 8 0 1 1 0-16Z",
}

export const STATUS_SYMBOL_FILLED: Record<ReviewStatus, boolean> = {
  pending_review: false,
  confirmed: true,
  rejected: false,
}

export const STATUS_NAME: Record<ReviewStatus, string> = {
  pending_review: "To review",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

export type SensorKind = "radar" | "optical" | "thermal" | "ground"

export const SENSOR_KIND: Record<Sensor, SensorKind> = {
  "sentinel-1": "radar",
  "sentinel-2": "optical",
  "sentinel-3": "thermal",
  "thermal-ground": "ground",
}

export const SENSOR_KIND_ORDER: SensorKind[] = [
  "radar",
  "optical",
  "thermal",
  "ground",
]

export const SENSOR_KIND_NAME: Record<SensorKind, string> = {
  radar: "Radar",
  optical: "Optical",
  thermal: "Thermal",
  ground: "Ground sensor",
}

export const SENSOR_GLYPH_PATH: Record<SensorKind, string> = {
  radar: "M2.5 2.5h7v7h-7Z",
  optical: "M6 2 10.2 9.5H1.8Z",
  thermal: "M6 2.2a3.8 3.8 0 1 1 0 7.6 3.8 3.8 0 1 1 0-7.6Z",
  ground: "M6 1.5v9M1.5 6h9",
}

export const SENSOR_GLYPH_STROKE_ONLY: Record<SensorKind, boolean> = {
  radar: false,
  optical: false,
  thermal: false,
  ground: true,
}

export const sensorKindsOf = (sensors: Sensor[]): SensorKind[] => {
  const kinds = new Set(sensors.map((sensor) => SENSOR_KIND[sensor]))
  return SENSOR_KIND_ORDER.filter((kind) => kinds.has(kind))
}
