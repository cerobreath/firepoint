import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { paths } from "@/config/paths"
import { useNow } from "@/hooks/use-now"
import { useDevices } from "@/lib/api/devices/get-devices"
import type { Device } from "@/types/api"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import {
  DEVICE_STATE,
  detectionsLabel,
  formatLastReport,
} from "../utils/sensor-format"

import { GroundNodeGlyph, StateText } from "./sensor-glyph"
import {
  SectionLoadError,
  SectionMessage,
  SensorsSection,
} from "./sensors-section"

export const DIAGNOSTICS_PANE_ID = "node-diagnostics"

const ROW_ACTION =
  "h-8 rounded-[2px] px-0 text-[15px] leading-[18px] font-bold text-primary hover:bg-transparent hover:text-primary hover:underline dark:hover:bg-transparent"

const ROW_GRID =
  "grid h-12 grid-cols-[280px_240px_200px_1fr_auto] items-center border-b border-hairline text-[15px] leading-[18px]"

type GroundNodeRowProps = {
  device: Device
  now: number
  selected: boolean
  onToggleDiagnostics: (deviceId: string) => void
}

function GroundNodeRow({
  device,
  now,
  selected,
  onToggleDiagnostics,
}: GroundNodeRowProps) {
  const label = device.label ?? device.device_id
  return (
    <li aria-label={label} className={ROW_GRID}>
      <span className="flex min-w-0 items-center gap-2">
        <GroundNodeGlyph />
        <span className="truncate text-text-1">{label}</span>
        {device.label && (
          <span className="ml-0.5 shrink-0 text-[13px] leading-4 text-text-2">
            {device.device_id}
          </span>
        )}
      </span>
      <span className="flex items-center gap-3">
        <span className="text-text-2">Last report</span>
        <span className="text-text-1">{formatLastReport(device, now)}</span>
      </span>
      <span className="flex items-center gap-1.5">
        <span className="text-text-1">{device.evidence_24h}</span>
        <span className="text-text-2">
          {detectionsLabel(device.evidence_24h)}
        </span>
      </span>
      <StateText reading={DEVICE_STATE[device.state]} />
      <span className="flex items-center gap-6">
        {device.state !== "revoked" && (
          <Button asChild variant="ghost" className={ROW_ACTION}>
            <Link
              to={paths.camera.getHref(device.device_id)}
              aria-label={`Live view, ${label}`}
            >
              Live view
            </Link>
          </Button>
        )}
        <Button
          variant="ghost"
          aria-expanded={selected}
          aria-controls={selected ? DIAGNOSTICS_PANE_ID : undefined}
          onClick={() => onToggleDiagnostics(device.device_id)}
          className={ROW_ACTION}
        >
          {selected ? "Hide diagnostics" : "Show diagnostics"}
        </Button>
      </span>
    </li>
  )
}

type GroundNodesProps = {
  selectedNodeId: string | null
  onToggleDiagnostics: (deviceId: string) => void
}

export function GroundNodes({
  selectedNodeId,
  onToggleDiagnostics,
}: GroundNodesProps) {
  const devices = useDevices()
  const now = useNow()
  const showSkeleton = useDelayedFlag(devices.isPending)

  return (
    <SensorsSection title="Ground nodes">
      <div className="mt-[13px] h-px bg-hairline" />
      {devices.isError && !devices.data && (
        <SectionLoadError onRetry={() => void devices.refetch()}>
          Ground node status could not be loaded.
        </SectionLoadError>
      )}
      {devices.data?.length === 0 && (
        <SectionMessage>No ground nodes registered.</SectionMessage>
      )}
      {showSkeleton && (
        <div className="flex h-12 items-center border-b border-hairline">
          <Skeleton className="h-[18px] w-[480px] rounded-[2px] bg-surface-2" />
        </div>
      )}
      {devices.data && devices.data.length > 0 && (
        <ul aria-label="Ground nodes">
          {devices.data.map((device) => (
            <GroundNodeRow
              key={device.device_id}
              device={device}
              now={now}
              selected={device.device_id === selectedNodeId}
              onToggleDiagnostics={onToggleDiagnostics}
            />
          ))}
        </ul>
      )}
    </SensorsSection>
  )
}
