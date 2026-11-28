import type { ReactNode } from "react"

import { useNow } from "@/hooks/use-now"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { useDevices } from "@/lib/api/devices/get-devices"
import { useFeeds } from "@/lib/api/feeds/get-feeds"
import { cn } from "@/lib/utils"
import type { Candidate, Device, Feed, SatelliteSensor } from "@/types/api"

import { lastReportAt } from "../utils/sensor-format"
import {
  dayTicks,
  inWindow,
  percentAt,
  type TimeWindow,
} from "../utils/timeline"

import { FeedGlyph, GroundNodeGlyph } from "./sensor-glyph"

const WINDOW_MS = 7 * 86_400_000
const HOUR_MS = 3_600_000
const SATELLITES: readonly SatelliteSensor[] = [
  "sentinel-1",
  "sentinel-2",
  "sentinel-3",
]
const SATELLITE_LANE: Record<SatelliteSensor, string> = {
  "sentinel-1": "Sentinel-1",
  "sentinel-2": "Sentinel-2",
  "sentinel-3": "Sentinel-3",
}

type Lane = {
  key: string
  label: string
  glyph: ReactNode
  marks: number[]
  silentFrom: number | null
}

export function observationTimes(
  candidates: readonly Candidate[],
  matches: (evidence: Candidate["properties"]["evidence"][number]) => boolean,
  window: TimeWindow
) {
  const seen = new Set<string>()
  const times: number[] = []
  for (const candidate of candidates)
    for (const evidence of candidate.properties.evidence) {
      if (seen.has(evidence.evidence_id) || !matches(evidence)) continue
      seen.add(evidence.evidence_id)
      const at = Date.parse(evidence.observed_at)
      if (inWindow(at, window)) times.push(at)
    }
  return times
}

const feedSilentFrom = (feed: Feed | undefined) =>
  feed?.state === "overdue" && feed.last_observed_at
    ? Date.parse(feed.last_observed_at) + feed.expected_revisit_h * HOUR_MS
    : null

function deviceSilentFrom(device: Device) {
  if (device.state !== "offline" && device.state !== "degraded") return null
  const at = lastReportAt(device)
  return at ? Date.parse(at) : null
}

function MarkLane({ lane, window }: { lane: Lane; window: TimeWindow }) {
  const silentLeft =
    lane.silentFrom === null ? null : percentAt(lane.silentFrom, window)
  return (
    <div className="flex h-7 items-center">
      <dt className="flex w-28 shrink-0 items-center gap-2 text-[13px] leading-4 text-text-2 sm:w-36">
        {lane.glyph}
        <span className="truncate">{lane.label}</span>
      </dt>
      <dd className="relative h-full flex-1 border-b border-hairline/50">
        {lane.marks.map((at) => (
          <span
            key={at}
            className="absolute top-2 h-3.5 w-0.5 bg-text-2"
            style={{ left: `${percentAt(at, window)}%` }}
          />
        ))}
        {silentLeft !== null && silentLeft < 100 && (
          <span
            title="Silent"
            className="absolute top-2 h-3.5 border-t-2 border-stale bg-stale/20"
            style={{ left: `${silentLeft}%`, right: 0 }}
          />
        )}
      </dd>
    </div>
  )
}

export function CoverageTimeline({ className }: { className?: string }) {
  const now = useNow(60_000)
  const feeds = useFeeds()
  const devices = useDevices()
  const candidates = useCandidates()
  const window = { from: now - WINDOW_MS, to: now }
  const features = candidates.data?.features ?? []

  const lanes: Lane[] = [
    ...SATELLITES.map((sensor) => ({
      key: sensor,
      label: SATELLITE_LANE[sensor],
      glyph: <FeedGlyph sensor={sensor} />,
      marks: observationTimes(
        features,
        (evidence) => evidence.sensor === sensor,
        window
      ),
      silentFrom: feedSilentFrom(
        feeds.data?.find((feed) => feed.sensor === sensor)
      ),
    })),
    ...(devices.data ?? [])
      .filter((device) => device.state !== "revoked")
      .map((device) => ({
        key: device.device_id,
        label: device.device_id,
        glyph: <GroundNodeGlyph />,
        marks: observationTimes(
          features,
          (evidence) => evidence.device_id === device.device_id,
          window
        ),
        silentFrom: deviceSilentFrom(device),
      })),
  ]

  return (
    <section
      aria-labelledby="coverage-title"
      className={cn("flex flex-col", className)}
    >
      <h2
        id="coverage-title"
        className="flex h-12 shrink-0 items-center text-[15px] leading-[18px] font-bold text-text-1"
      >
        Last 7 days
      </h2>
      <dl>
        {lanes.map((lane) => (
          <MarkLane key={lane.key} lane={lane} window={window} />
        ))}
      </dl>
      <div aria-hidden className="relative ml-28 h-6 sm:ml-36">
        {dayTicks(window).map((tick, index, ticks) => (
          <span
            key={tick.label}
            className={cn(
              "absolute top-1 text-[12px] leading-4 whitespace-nowrap text-text-2",
              index === ticks.length - 1
                ? "-translate-x-full"
                : "-translate-x-1/2",
              (ticks.length - 1 - index) % 2 === 1 && "max-sm:hidden"
            )}
            style={{ left: `${percentAt(tick.at, window)}%` }}
          >
            {tick.label}
          </span>
        ))}
      </div>
    </section>
  )
}
