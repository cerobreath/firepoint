import type { CandidateProperties, Evidence, Sensor } from "@/types/api"
import {
  corridorName,
  groundSiteName,
  groundVerdict,
  isRelativeContrast,
  kindLabel,
  relativeContrastShort,
  staticSeconds,
} from "@/utils/ground-evidence"
import { isAccessObstruction } from "@/utils/passability"

export const THERMAL_FALLBACK_LABEL = "Thermal anomaly"

export type ThermalSummary = { label: string; detail: string | null }

const joined = (parts: (string | null)[]) => {
  const present = parts.filter((part): part is string => part !== null)
  return present.length > 0 ? present.join(" · ") : null
}

export function thermalSummary(evidence: Evidence): ThermalSummary {
  const site = groundSiteName(evidence)
  if (isAccessObstruction(evidence)) {
    const seconds = staticSeconds(evidence)
    const corridor = corridorName(evidence)
    return {
      label: kindLabel(evidence),
      detail: joined([
        corridor,
        seconds !== null ? `static ${Math.round(seconds)} s` : null,
        corridor === site ? null : site,
      ]),
    }
  }
  return {
    label: groundVerdict(evidence) ?? kindLabel(evidence),
    detail: joined([
      isRelativeContrast(evidence) ? relativeContrastShort(evidence) : null,
      site,
    ]),
  }
}

const SENSOR_SHORT_NAME: Record<Sensor, string> = {
  "sentinel-1": "Sentinel-1",
  "sentinel-2": "Sentinel-2",
  "sentinel-3": "Sentinel-3",
  "thermal-ground": "ground sensor",
}

const SENSOR_ORDER: Sensor[] = [
  "sentinel-1",
  "sentinel-2",
  "sentinel-3",
  "thermal-ground",
]

const AND_LIST = new Intl.ListFormat("en-GB", {
  style: "long",
  type: "conjunction",
})

export function formatSensorList(sensors: readonly Sensor[]) {
  const names = SENSOR_ORDER.filter((sensor) => sensors.includes(sensor)).map(
    (sensor) => SENSOR_SHORT_NAME[sensor]
  )
  const text = AND_LIST.format(names)
  return text.charAt(0).toUpperCase() + text.slice(1)
}

export const detectionTitle = (
  properties: Pick<CandidateProperties, "nearest_site" | "centroid">
) =>
  properties.nearest_site?.name ??
  `${properties.centroid[1].toFixed(4)}, ${properties.centroid[0].toFixed(4)}`

const DEVICE_SOURCE_PREFIX = "device:"

export const deviceOfSource = (source: string | undefined) =>
  source?.startsWith(DEVICE_SOURCE_PREFIX)
    ? source.slice(DEVICE_SOURCE_PREFIX.length)
    : (source ?? "Ground node")

export const formatClockMinutes = (epochMs: number) =>
  `${new Date(epochMs).toISOString().slice(11, 16)} UTC`

export const aggregateLabel = (count: number) =>
  `${count} new high-priority detections`
