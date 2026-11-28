import type { Evidence } from "@/types/api"

const KIND_LABEL: Record<string, string> = {
  backscatter_change: "Radar backscatter change",
  burn_scar: "Burn scar",
  active_fire: "Active fire",
  frp_hotspot: "Thermal hotspot (FRP)",
  thermal_anomaly: "Thermal ground",
  access_obstruction: "Access obstruction",
}

export const kindLabel = (evidence: Pick<Evidence, "kind">) => {
  const known = KIND_LABEL[evidence.kind]
  if (known) return known
  const words = evidence.kind.replace(/_/g, " ")
  return words.charAt(0).toUpperCase() + words.slice(1)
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

export const corridorName = (evidence: Evidence) =>
  stringAttr(evidence, "corridor_name") ?? stringAttr(evidence, "corridor_id")

export const staticSeconds = (evidence: Evidence) =>
  evidence.magnitude_unit === "s"
    ? evidence.magnitude
    : numberAttr(evidence, "persistence_s")

export function accessSummary(evidence: Evidence): string {
  const corridor = corridorName(evidence)
  const seconds = staticSeconds(evidence)
  return [
    kindLabel(evidence),
    corridor,
    seconds !== null ? `static ${Math.round(seconds)} s` : null,
  ]
    .filter((part): part is string => part !== null)
    .join(" · ")
}

export type AccessSite = { name: string; distanceM: number | null }

export function accessSite(evidence: Evidence): AccessSite | null {
  const linked = evidence.nearest_site
  const reported = stringAttr(evidence, "site_name")
  if (linked) return { name: linked.name, distanceM: linked.distance_m }
  return reported ? { name: reported, distanceM: null } : null
}

export const positionSource = (evidence: Evidence) =>
  stringAttr(evidence, "position_source")

export const isRelativeOnly = (evidence: Evidence) =>
  evidence.attrs?.relative_only === true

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
  if (evidence.kind === "access_obstruction") return accessSummary(evidence)
  const zScore =
    evidence.magnitude_unit === "z"
      ? `z ${evidence.magnitude.toFixed(1)}`
      : null
  return [groundVerdict(evidence), groundMeasures(evidence), zScore]
    .filter((part): part is string => part !== null)
    .join(" · ")
}
