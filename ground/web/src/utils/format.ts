import type { ReviewStatus, Sensor } from "@/types/api"

export const SENSOR_LABEL: Record<Sensor, string> = {
  "sentinel-1": "S1",
  "sentinel-2": "S2",
  "sentinel-3": "S3",
  "thermal-ground": "Thermal",
}

export const SENSOR_NAME: Record<Sensor, string> = {
  "sentinel-1": "Sentinel-1 radar",
  "sentinel-2": "Sentinel-2 optical",
  "sentinel-3": "Sentinel-3 FRP",
  "thermal-ground": "Thermal node",
}

export const SENSOR_TOKEN: Record<Sensor, string> = {
  "sentinel-1": "--chart-1",
  "sentinel-2": "--chart-2",
  "sentinel-3": "--chart-5",
  "thermal-ground": "--chart-3",
}

export const SENSOR_SWATCH: Record<Sensor, string> = {
  "sentinel-1": "bg-chart-1",
  "sentinel-2": "bg-chart-2",
  "sentinel-3": "bg-chart-5",
  "thermal-ground": "bg-chart-3",
}

export const STATUS_LABEL: Record<ReviewStatus, string> = {
  pending_review: "Pending",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

export const pct = (v: number, digits = 0) => `${(v * 100).toFixed(digits)}%`

export const formatUtc = (iso: string | null | undefined) =>
  iso
    ? `${new Date(iso).toISOString().replace("T", " ").slice(0, 16)} UTC`
    : "—"

export function timeAgo(iso: string | null | undefined, now = Date.now()) {
  if (!iso) return "never"
  const s = Math.max(0, (now - new Date(iso).getTime()) / 1000)
  if (s < 60) return `${Math.round(s)} s ago`
  if (s < 3600) return `${Math.round(s / 60)} min ago`
  if (s < 86400) return `${Math.round(s / 3600)} h ago`
  return `${Math.round(s / 86400)} d ago`
}

export const placeLabel = (
  centroid: [number, number],
  site?: { kind: string; name: string } | null
) =>
  site
    ? `${site.kind} · ${site.name}`
    : `${centroid[1].toFixed(4)}, ${centroid[0].toFixed(4)}`
