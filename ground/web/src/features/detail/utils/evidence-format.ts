import type { Evidence, Sensor } from "@/types/api"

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

const KIND_LABEL: Record<string, string> = {
  backscatter_change: "Radar backscatter change",
  burn_scar: "Burn scar",
  active_fire: "Active fire",
  frp_hotspot: "Thermal hotspot (FRP)",
  thermal_anomaly: "Thermal ground",
}

export const kindLabel = (evidence: Pick<Evidence, "kind">) => {
  const known = KIND_LABEL[evidence.kind]
  if (known) return known
  const words = evidence.kind.replace(/_/g, " ")
  return words.charAt(0).toUpperCase() + words.slice(1)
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
  if (kind === "backscatter_change" && unit === "z")
    return `${sigmaSign(attrs?.direction)}${magnitude.toFixed(1)}σ`
  if (kind === "active_fire" && unit === "px") return pixels(magnitude)
  if (unit === "dNBR") return `dNBR ${trimNumber(magnitude, 2)}`
  if (unit === "MW") return `${trimNumber(magnitude, 1)} MW`
  return `${trimNumber(magnitude, 2)} ${unit}`
}

const stringAttr = (evidence: Evidence, key: string) => {
  const value = evidence.attrs?.[key]
  return typeof value === "string" && value.length > 0 ? value : null
}

const numberAttr = (evidence: Evidence, key: string) => {
  const value = evidence.attrs?.[key]
  return typeof value === "number" && Number.isFinite(value) ? value : null
}

const capitalizeWords = (text: string) =>
  text.replace(/_/g, " ").replace(/^./, (first) => first.toUpperCase())

const GROUND_LABEL: Record<string, string> = {
  hotspot: "Hotspot",
  warm_moving: "Warm, moving",
}

const GROUND_VERIFICATION: Record<string, string> = {
  static: "Static",
  moving: "Moving",
}

export function groundVerdict(evidence: Evidence): string | null {
  const label = stringAttr(evidence, "label")
  const verified = stringAttr(evidence, "verified")
  const parts = [
    label ? (GROUND_LABEL[label] ?? capitalizeWords(label)) : null,
    verified
      ? (GROUND_VERIFICATION[verified] ?? capitalizeWords(verified))
      : null,
  ].filter((part): part is string => part !== null)
  return parts.length > 0 ? parts.join(" · ") : null
}

export function groundMeasures(evidence: Evidence): string | null {
  const duration = numberAttr(evidence, "duration_s")
  const hits = numberAttr(evidence, "hits")
  const parts = [
    duration !== null ? `${Math.round(duration)} s` : null,
    hits !== null ? `${hits} hit${hits === 1 ? "" : "s"}` : null,
  ].filter((part): part is string => part !== null)
  return parts.length > 0 ? parts.join(" · ") : null
}

export const groundSource = (evidence: Evidence) =>
  evidence.device_id ?? evidence.source

export type GroundGroup = { lead: Evidence; count: number }

export function groupGroundEvidence(evidence: Evidence[]): GroundGroup[] {
  const groups = new Map<string, GroundGroup>()
  for (const item of newestFirst(evidence)) {
    const key = groundSource(item)
    const group = groups.get(key)
    if (group) group.count += 1
    else groups.set(key, { lead: item, count: 1 })
  }
  return [...groups.values()]
}

export const newestFirst = (evidence: Evidence[]) =>
  [...evidence].sort((a, b) => b.observed_at.localeCompare(a.observed_at))

export const isGround = (evidence: Evidence) =>
  evidence.sensor === "thermal-ground"

export type GroundCrop = Evidence & { crop_url: string }

export const hasCrop = (evidence: Evidence): evidence is GroundCrop =>
  evidence.crop_url !== null

export const groundCropsNewestFirst = (evidence: Evidence[]): GroundCrop[] =>
  newestFirst(evidence.filter(isGround)).filter(hasCrop)

export const cropTitle = (evidence: Evidence, observedAt: string) =>
  `${kindLabel(evidence)} · ${groundSource(evidence)} · ${observedAt} UTC`

export function cropDescription(evidence: Evidence): string {
  const zScore =
    evidence.magnitude_unit === "z"
      ? `z ${evidence.magnitude.toFixed(1)}`
      : null
  return [groundVerdict(evidence), groundMeasures(evidence), zScore]
    .filter((part): part is string => part !== null)
    .join(" · ")
}
