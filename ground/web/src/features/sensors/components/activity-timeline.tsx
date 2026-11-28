import type { ReactNode } from "react"

import { useNow } from "@/hooks/use-now"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { cn } from "@/lib/utils"
import type { Device } from "@/types/api"

import { useNodeHistory } from "../hooks/use-node-history"
import { HISTORY_WINDOW_MS } from "../stores/node-history"
import { recentDeviceDetections } from "../utils/device-detections"
import { cameraMoves, linkSegments } from "../utils/node-activity"
import {
  inWindow,
  minuteTicks,
  percentAt,
  type TimeWindow,
} from "../utils/timeline"

import { ReviewGlyph } from "./sensor-glyph"
import { Sparkline } from "./sparkline"

const TICK_MINUTES = 5

function Lane({ label, children }: { label: string; children: ReactNode }) {
  return (
    <div className="flex h-6 items-center">
      <dt className="w-28 shrink-0 text-[13px] leading-4 text-text-2">
        {label}
      </dt>
      <dd className="relative h-full flex-1 border-b border-hairline/50">
        {children}
      </dd>
    </div>
  )
}

const at = (time: number, window: TimeWindow) => ({
  left: `${percentAt(time, window)}%`,
})

export function ActivityTimeline({
  device,
  className,
}: {
  device: Device
  className?: string
}) {
  const now = useNow(5000)
  const samples = useNodeHistory(device.device_id)
  const candidates = useCandidates()
  const window = { from: now - HISTORY_WINDOW_MS, to: now }
  const flagged = recentDeviceDetections(
    candidates.data?.features ?? [],
    device.device_id,
    Number.POSITIVE_INFINITY
  ).filter((detection) =>
    inWindow(Date.parse(detection.evidence.observed_at), window)
  )
  const fps = samples.flatMap((sample) =>
    sample.fps === null ? [] : [{ at: sample.at, value: sample.fps }]
  )

  return (
    <section
      aria-label="Last 30 min"
      className={cn("px-4 pt-3 pb-2", className)}
    >
      <h2 className="mb-2 text-[15px] leading-[18px] font-bold text-text-1">
        Last 30 min
      </h2>
      <dl>
        <Lane label="Link">
          {linkSegments(samples).map((segment) => (
            <span
              key={segment.from}
              title={segment.up ? "Link up" : "Link down"}
              className={cn(
                "absolute top-2 h-1.5",
                segment.up ? "bg-live/55" : "bg-stale"
              )}
              style={{
                left: `${percentAt(segment.from, window)}%`,
                width: `${percentAt(segment.to, window) - percentAt(segment.from, window)}%`,
              }}
            />
          ))}
        </Lane>
        <Lane label="Frame rate">
          <Sparkline
            values={fps}
            window={window}
            min={0}
            className="absolute inset-x-0 top-0.5 w-full"
          />
        </Lane>
        <Lane label="Flagged">
          {flagged.map(({ evidence, status }) => (
            <span
              key={evidence.evidence_id}
              className="absolute top-1.5 -translate-x-1/2"
              style={at(Date.parse(evidence.observed_at), window)}
            >
              <ReviewGlyph status={status} />
            </span>
          ))}
        </Lane>
        <Lane label="Camera moved">
          {cameraMoves(samples).map((time) => (
            <span
              key={time}
              className="absolute top-1.5 h-3.5 w-0.5 bg-ops-chalk"
              style={at(time, window)}
            />
          ))}
        </Lane>
      </dl>
      <div aria-hidden className="relative ml-28 h-6">
        {minuteTicks(window, TICK_MINUTES).map((tick, index, ticks) => (
          <span
            key={tick.label}
            className={cn(
              "absolute top-1 text-[12px] leading-4 whitespace-nowrap text-text-2",
              index === 0 && "translate-x-0",
              index === ticks.length - 1 && "-translate-x-full",
              index > 0 && index < ticks.length - 1 && "-translate-x-1/2",
              (ticks.length - 1 - index) % 2 === 1 && "max-sm:hidden"
            )}
            style={at(tick.at, window)}
          >
            {tick.label}
          </span>
        ))}
      </div>
    </section>
  )
}
