import type { ReactNode } from "react"

import { useNow } from "@/hooks/use-now"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import type { Device, DeviceDiagnostics } from "@/types/api"
import { formatAge } from "@/utils/format-time"

import {
  formatFrameRate,
  formatLatency,
  formatErrorRadius,
  formatPositionSource,
  formatQueue,
  linkReading,
  syncReading,
} from "../utils/sensor-format"

import { DiagnosticSpec } from "./diagnostic-spec"
import { ReadingValue } from "./sensor-glyph"

function TelemetryGroup({
  title,
  children,
}: {
  title: string
  children: ReactNode
}) {
  return (
    <div className="border-b border-hairline py-4 last:border-b-0">
      <h3 className="mb-3 text-[15px] leading-[18px] font-bold text-text-1">
        {title}
      </h3>
      <dl className="grid grid-cols-2 gap-x-4 gap-y-4">{children}</dl>
    </div>
  )
}

function Readings({ status }: { status: DeviceDiagnostics }) {
  return (
    <>
      <TelemetryGroup title="Detector">
        <DiagnosticSpec label="Frame rate">
          {formatFrameRate(status.fps)}
        </DiagnosticSpec>
        <DiagnosticSpec label="Latency p95">
          {formatLatency(status.latency_ms_p95)}
        </DiagnosticSpec>
        <DiagnosticSpec label="Active tracks">
          {status.active_tracks}
        </DiagnosticSpec>
        <DiagnosticSpec label="Camera moves">
          {status.camera_moves}
        </DiagnosticSpec>
      </TelemetryGroup>
      <TelemetryGroup title="Link">
        <DiagnosticSpec label="Link">
          <ReadingValue reading={linkReading(status.link)} />
        </DiagnosticSpec>
        <DiagnosticSpec label="Sync">
          <ReadingValue reading={syncReading(status.sync_online)} />
        </DiagnosticSpec>
        <DiagnosticSpec label="Queue">
          {formatQueue(status.queue_pending)}
        </DiagnosticSpec>
      </TelemetryGroup>
      <TelemetryGroup title="Suppressed">
        <DiagnosticSpec label="Repeats">
          {status.suppressed.repeats}
        </DiagnosticSpec>
        <DiagnosticSpec label="Residual heat">
          {status.suppressed.residual_heat}
        </DiagnosticSpec>
        <DiagnosticSpec label="Reflections">
          {status.suppressed.reflection}
        </DiagnosticSpec>
        <DiagnosticSpec label="Weak">{status.suppressed.weak}</DiagnosticSpec>
      </TelemetryGroup>
      <TelemetryGroup title="Position">
        <DiagnosticSpec label="Error radius">
          {formatErrorRadius(status.site)}
        </DiagnosticSpec>
        <DiagnosticSpec label="Source">
          {formatPositionSource(status.site)}
        </DiagnosticSpec>
      </TelemetryGroup>
    </>
  )
}

function TelemetryNote({ children }: { children: ReactNode }) {
  return <p className="pt-4 text-[13px] leading-4 text-text-2">{children}</p>
}

export function LiveTelemetry({ device }: { device: Device }) {
  const whoami = useWhoami()
  const now = useNow()
  const canSeeDiagnostics = whoami.data?.can_review === true
  const status = device.status

  return (
    <aside
      aria-label={`Telemetry for ${device.device_id}`}
      className="flex flex-col"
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
        <>
          <Readings status={status} />
          {device.last_heartbeat_at && (
            <TelemetryNote>
              From the node's heartbeat{" "}
              {formatAge(now - Date.parse(device.last_heartbeat_at))} ago.
            </TelemetryNote>
          )}
        </>
      )}
    </aside>
  )
}
