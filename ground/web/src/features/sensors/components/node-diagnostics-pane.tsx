import { m } from "framer-motion"
import { PanelRightClose } from "lucide-react"
import type { ReactNode } from "react"

import { Button } from "@/components/ui/button"
import { useNow } from "@/hooks/use-now"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { cn } from "@/lib/utils"
import type { Device, DeviceDiagnostics } from "@/types/api"
import { formatAge } from "@/utils/format-time"

import {
  formatFrameRate,
  formatLatency,
  formatPosition,
  formatQueue,
  linkReading,
} from "../utils/sensor-format"
import { diagnosticsPaneMotion } from "../utils/sensors-motion"

import { DiagnosticSpec } from "./diagnostic-spec"
import { DIAGNOSTICS_PANE_ID } from "./ground-nodes"
import { LiveViewBlock } from "./live-view-block"
import { ReadingValue } from "./sensor-glyph"

function PaneBlock({
  children,
  className,
}: {
  children: ReactNode
  className?: string
}) {
  return (
    <div className={cn("border-b border-hairline px-4", className)}>
      {children}
    </div>
  )
}

function Diagnostics({
  status,
  reportedAt,
}: {
  status: DeviceDiagnostics
  reportedAt: string | null
}) {
  const now = useNow()
  return (
    <>
      <PaneBlock className="pt-5 pb-[22px]">
        <dl className="grid grid-cols-[168px_1fr] gap-y-5">
          <DiagnosticSpec label="Frame rate">
            {formatFrameRate(status.fps)}
          </DiagnosticSpec>
          <DiagnosticSpec label="Latency p95">
            {formatLatency(status.latency_ms_p95)}
          </DiagnosticSpec>
          <DiagnosticSpec label="Link">
            <ReadingValue reading={linkReading(status.link)} />
          </DiagnosticSpec>
          <DiagnosticSpec label="Queue">
            {formatQueue(status.queue_pending)}
          </DiagnosticSpec>
          <DiagnosticSpec label="Camera moves">
            {status.camera_moves}
          </DiagnosticSpec>
          <DiagnosticSpec label="Active tracks">
            {status.active_tracks}
          </DiagnosticSpec>
        </dl>
      </PaneBlock>
      <PaneBlock className="pt-[17px] pb-5">
        <h3 className="text-[15px] leading-[18px] font-bold text-text-1">
          Suppressed
        </h3>
        <dl className="mt-2.5 grid grid-cols-[112px_120px_1fr]">
          <DiagnosticSpec label="Repeats">
            {status.suppressed.repeats}
          </DiagnosticSpec>
          <DiagnosticSpec label="Residual heat">
            {status.suppressed.residual_heat}
          </DiagnosticSpec>
          <DiagnosticSpec label="Reflections">
            {status.suppressed.reflection}
          </DiagnosticSpec>
        </dl>
      </PaneBlock>
      <PaneBlock className="pt-[17px] pb-5">
        <dl>
          <DiagnosticSpec label="Position">
            {formatPosition(status.site)}
          </DiagnosticSpec>
        </dl>
      </PaneBlock>
      {reportedAt && (
        <PaneNote>
          From the node's heartbeat {formatAge(now - Date.parse(reportedAt))}{" "}
          ago.
        </PaneNote>
      )}
    </>
  )
}

function PaneNote({ children }: { children: ReactNode }) {
  return (
    <p className="px-4 pt-[15px] text-[13px] leading-4 text-text-2">
      {children}
    </p>
  )
}

type NodeDiagnosticsPaneProps = {
  device: Device
  onClose: () => void
}

export function NodeDiagnosticsPane({
  device,
  onClose,
}: NodeDiagnosticsPaneProps) {
  const whoami = useWhoami()
  const reduceMotion = useShouldReduceMotion()
  const canSeeDiagnostics =
    whoami.data?.can_review === true && device.status !== undefined

  return (
    <m.aside
      id={DIAGNOSTICS_PANE_ID}
      aria-label={`Diagnostics for ${device.device_id}`}
      {...diagnosticsPaneMotion(reduceMotion)}
      className="relative flex h-full w-[360px] shrink-0 flex-col overflow-y-auto border-l border-hairline bg-surface-1"
    >
      <div className="flex items-start justify-between border-b border-hairline px-4 pt-4 pb-4">
        <div className="flex min-w-0 flex-col gap-1.5">
          <h2 className="truncate text-[21px] leading-[26px] font-bold text-text-1">
            {device.device_id}
          </h2>
          {device.label && (
            <p className="truncate text-[15px] leading-[18px] text-text-2">
              {device.label}
            </p>
          )}
        </div>
        <Button
          variant="outline"
          size="icon-xs"
          aria-label="Close diagnostics"
          onClick={onClose}
          className="mt-0.5 size-6 rounded-[2px] border-hairline bg-transparent text-text-2 dark:border-hairline dark:bg-transparent"
        >
          <PanelRightClose className="size-3.5" strokeWidth={1.5} />
        </Button>
      </div>
      {device.state !== "revoked" && <LiveViewBlock device={device} />}
      {!canSeeDiagnostics && (
        <PaneNote>Diagnostics are available to operators.</PaneNote>
      )}
      {canSeeDiagnostics && device.status === null && (
        <PaneNote>This node has not reported diagnostics yet.</PaneNote>
      )}
      {canSeeDiagnostics && device.status && (
        <Diagnostics
          status={device.status}
          reportedAt={device.last_heartbeat_at}
        />
      )}
    </m.aside>
  )
}
