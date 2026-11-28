import type {
  Device,
  DeviceDiagnostics,
  DeviceState,
  FeedState,
  SatelliteSensor,
} from "@/types/api"
import { formatAge } from "@/utils/format-time"

export const FEED_NAME: Record<SatelliteSensor, string> = {
  "sentinel-1": "Sentinel-1 radar",
  "sentinel-2": "Sentinel-2 optical",
  "sentinel-3": "Sentinel-3 thermal",
}

export type StateReading = { text: string; abnormal: boolean }

export const FEED_STATE: Record<FeedState, StateReading> = {
  ok: { text: "OK", abnormal: false },
  overdue: { text: "Overdue", abnormal: true },
  unknown: { text: "Unknown", abnormal: false },
}

export const DEVICE_STATE: Record<DeviceState, StateReading> = {
  online: { text: "OK", abnormal: false },
  degraded: { text: "Degraded", abnormal: true },
  offline: { text: "Offline", abnormal: true },
  revoked: { text: "Revoked", abnormal: false },
}

const DAY_MONTH_UTC = new Intl.DateTimeFormat("en-GB", {
  day: "numeric",
  month: "short",
  timeZone: "UTC",
})

const pad2 = (value: number) => String(value).padStart(2, "0")

export function formatObservedAt(iso: string) {
  const at = new Date(iso)
  const clock = `${pad2(at.getUTCHours())}:${pad2(at.getUTCMinutes())}`
  return `${DAY_MONTH_UTC.format(at)} ${clock} UTC`
}

export const lastReportAt = (device: Device) =>
  device.last_heartbeat_at ?? device.last_seen_at

export function formatLastReport(device: Device, now: number) {
  const at = lastReportAt(device)
  return at ? `${formatAge(now - Date.parse(at))} ago` : "Never"
}

export const detectionsLabel = (count: number) =>
  count === 1 ? "detection in 24 h" : "detections in 24 h"

const LINK_LABEL: Record<DeviceDiagnostics["link"], StateReading> = {
  up: { text: "Up", abnormal: false },
  down: { text: "Down", abnormal: true },
  none: { text: "None", abnormal: false },
  "?": { text: "Unknown", abnormal: false },
}

export const linkReading = (link: DeviceDiagnostics["link"]) => LINK_LABEL[link]

export const formatFrameRate = (fps: number) => `${fps.toFixed(1)} fps`

export const formatLatency = (ms: number | null) =>
  ms === null ? "Not measured" : `${Math.round(ms)} ms`

export const formatQueue = (pending: number) => `${pending} pending`

export const formatPosition = (site: DeviceDiagnostics["site"]) =>
  site ? `Fixed site, ±${Math.round(site.uncertainty_m)} m` : "Not reported"

export const formatPositionSource = (site: DeviceDiagnostics["site"]) =>
  site
    ? site.source
        .replace(/[_+]/g, " ")
        .replace(/^./, (first) => first.toUpperCase())
    : "Not reported"

export function syncReading(syncOnline: boolean | null): StateReading {
  if (syncOnline === null) return { text: "Unknown", abnormal: false }
  return syncOnline
    ? { text: "Online", abnormal: false }
    : { text: "Buffering offline", abnormal: true }
}

export const formatErrorRadius = (site: DeviceDiagnostics["site"]) =>
  site ? `±${Math.round(site.uncertainty_m)} m` : "Not reported"
