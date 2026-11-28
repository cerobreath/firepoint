import type { Evidence, Sensor } from "@/types/api"
import {
  groundSource,
  isRelativeContrast,
  newestFirst,
  relativeContrastShort,
} from "@/utils/ground-evidence"

export {
  accessSite,
  accessSummary,
  corridorName,
  cropDescription,
  cropTitle,
  type GroundCrop,
  groundCropsNewestFirst,
  groundMeasures,
  groundSource,
  groundVerdict,
  hasCrop,
  isGround,
  isRelativeContrast,
  kindLabel,
  isRelativeOnly,
  newestFirst,
  type PositionSource,
  positionSource,
  relativeContrast,
  relativeContrastNote,
  relativeContrastShort,
  staticSeconds,
} from "@/utils/ground-evidence"

export type SensorLane = "radar" | "optical" | "thermal" | "ground"

export const LANE_OF_SENSOR: Record<Sensor, SensorLane> = {
  "sentinel-1": "radar",
  "sentinel-2": "optical",
  "sentinel-3": "thermal",
  "thermal-ground": "ground",
}

export const LANE_ORDER: SensorLane[] = [
  "radar",
  "optical",
  "thermal",
  "ground",
]

export const LANE_LABEL: Record<SensorLane, string> = {
  radar: "Radar",
  optical: "Optical",
  thermal: "Thermal",
  ground: "Ground",
}

const trimNumber = (value: number, digits: number) =>
  Number(value.toFixed(digits)).toString()

const MINUS = "−"

const sigmaSign = (direction: unknown) => {
  if (direction === "increase") return "+"
  if (direction === "decrease") return MINUS
  return ""
}

const pixels = (count: number) => {
  const rounded = Math.round(count)
  return `${rounded} pixel${rounded === 1 ? "" : "s"}`
}

export function evidenceValue(evidence: Evidence): string {
  const { kind, magnitude, magnitude_unit: unit, attrs } = evidence
  if (isRelativeContrast(evidence)) return relativeContrastShort(evidence)
  if (kind === "backscatter_change" && unit === "z")
    return `${sigmaSign(attrs?.direction)}${magnitude.toFixed(1)}σ`
  if (kind === "active_fire" && unit === "px") return pixels(magnitude)
  if (unit === "dNBR") return `dNBR ${trimNumber(magnitude, 2)}`
  if (unit === "MW") return `${trimNumber(magnitude, 1)} MW`
  return `${trimNumber(magnitude, 2)} ${unit}`
}

export type GroundGroup = { lead: Evidence; count: number }

export function groupGroundEvidence(evidence: Evidence[]): GroundGroup[] {
  const groups = new Map<string, GroundGroup>()
  for (const item of newestFirst(evidence)) {
    const key = `${groundSource(item)}|${item.kind}`
    const group = groups.get(key)
    if (group) group.count += 1
    else groups.set(key, { lead: item, count: 1 })
  }
  return [...groups.values()]
}
