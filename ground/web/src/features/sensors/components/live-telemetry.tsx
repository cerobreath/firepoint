import type { ReactNode } from "react"

import { useNow } from "@/hooks/use-now"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { cn } from "@/lib/utils"
import type { Device, DeviceDiagnostics } from "@/types/api"

import { useNodeHistory } from "../hooks/use-node-history"
import type { NodeSample } from "../stores/node-history"
import {
  formatFrameRate,
  formatLatency,
  linkReading,
  syncReading,
} from "../utils/sensor-format"

import { ReadingValue } from "./sensor-glyph"
import { Sparkline } from "./sparkline"

const SPARK_WINDOW_MS = 5 * 60_000

function Row({
  label,
  trend,
  children,
}: {
  label: string
  trend?: ReactNode
  children: ReactNode
}) {
  return (
    <div className="flex h-9 items-center gap-3 border-b border-hairline/60">
      <dt className="w-[7.5rem] shrink-0 text-[13px] leading-4 text-text-2">
        {label}
      </dt>
      <dd className="flex min-w-0 flex-1 items-center gap-3 text-[15px] leading-[18px] text-text-1">
        <span aria-hidden className="min-w-0 flex-1">
          {trend}
        </span>
        <span className="shrink-0">{children}</span>
      </dd>
    </div>
  )
}

const series = (
  samples: readonly NodeSample[],
  pick: (sample: NodeSample) => number | null
) =>
  samples.flatMap((sample) => {
    const value = pick(sample)
    return value === null ? [] : [{ at: sample.at, value }]
  })

function Readings({
  status,
  samples,
  now,
}: {
  status: DeviceDiagnostics
  samples: readonly NodeSample[]
  now: number
}) {
  const window = { from: now - SPARK_WINDOW_MS, to: now }
  const recent = samples.filter((sample) => sample.at >= window.from)
  return (
    <>
      <dl>
        <Row
          label="Frame rate"
          trend={
            <Sparkline
              values={series(recent, (sample) => sample.fps)}
              window={window}
              min={0}
              className="w-full"
            />
          }
        >
          {formatFrameRate(status.fps)}
        </Row>
        <Row
          label="Latency p95"
          trend={
            <Sparkline
              values={series(recent, (sample) => sample.latencyMs)}
              window={window}
              min={0}
              className="w-full"
            />
          }
        >
          {formatLatency(status.latency_ms_p95)}
        </Row>
        <Row label="Tracks">{status.active_tracks}</Row>
        <Row label="Link">
          <ReadingValue reading={linkReading(status.link)} />
        </Row>
        <Row label="Sync">
          <ReadingValue reading={syncReading(status.sync_online)} />
        </Row>
        <Row label="Queue">
          <ReadingValue
            reading={{
              text: String(status.queue_pending),
              abnormal: status.queue_pending > 0 && status.link !== "up",
            }}
          />
        </Row>
      </dl>
      <h3 className="mt-6 mb-1 text-[13px] leading-4 text-text-2">
        Suppressed, 24 h
      </h3>
      <dl>
        <Row label="Repeats">{status.suppressed.repeats}</Row>
        <Row label="Residual heat">{status.suppressed.residual_heat}</Row>
        <Row label="Reflections">{status.suppressed.reflection}</Row>
        <Row label="Weak">{status.suppressed.weak}</Row>
      </dl>
    </>
  )
}

function TelemetryNote({ children }: { children: ReactNode }) {
  return <p className="text-[13px] leading-4 text-text-2">{children}</p>
}

export function LiveTelemetry({
  device,
  className,
}: {
  device: Device
  className?: string
}) {
  const whoami = useWhoami()
  const now = useNow(5000)
  const samples = useNodeHistory(device.device_id)
  const canSeeDiagnostics = whoami.data?.can_review === true
  const status = device.status

  return (
    <aside
      aria-label={`Telemetry for ${device.device_id}`}
      className={cn("px-4 py-3", className)}
    >
      {!canSeeDiagnostics && (
        <TelemetryNote>Diagnostics are available to operators.</TelemetryNote>
      )}
      {canSeeDiagnostics && !status && (
        <TelemetryNote>
          This node has not reported diagnostics yet.
        </TelemetryNote>
      )}
      {canSeeDiagnostics && status && (
        <Readings status={status} samples={samples} now={now} />
      )}
    </aside>
  )
}
