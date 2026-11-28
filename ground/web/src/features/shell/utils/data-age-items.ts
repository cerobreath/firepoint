import type { StreamState } from "@/lib/live-stream"
import type { Device, Feed, SatelliteSensor } from "@/types/api"
import { ageSince, formatAge } from "@/utils/format-time"

export type DataAgeItem = {
  id: string
  label: string
  value: string
  stale: boolean
}

export const FEED_LABEL: Record<SatelliteSensor, string> = {
  "sentinel-1": "Radar",
  "sentinel-2": "Optical",
  "sentinel-3": "Thermal",
}

const NO_DATA = "no data"

export const feedItems = (feeds: Feed[], now: number): DataAgeItem[] =>
  feeds.map((feed) => ({
    id: feed.sensor,
    label: FEED_LABEL[feed.sensor],
    value: ageSince(feed.last_observed_at, now) ?? NO_DATA,
    stale: feed.state !== "ok",
  }))

export function groundNodeItem(devices: Device[]): DataAgeItem | null {
  const enrolled = devices.filter((device) => device.state !== "revoked")
  const online = enrolled.filter((device) => device.state === "online")
  if (enrolled.length === 0 || online.length === enrolled.length) return null
  return {
    id: "ground-nodes",
    label: "Ground nodes",
    value: `${online.length}/${enrolled.length}`,
    stale: true,
  }
}

export function streamItem(
  stream: {
    state: StreamState
    lastEventAt: number | null
    lostAt: number | null
  },
  now: number
): DataAgeItem | null {
  if (stream.state !== "reconnecting") return null
  const since = stream.lastEventAt ?? stream.lostAt
  return {
    id: "updates",
    label: "Updates",
    value: since === null ? NO_DATA : formatAge(now - since),
    stale: true,
  }
}
