import { Link } from "react-router"

import { Skeleton } from "@/components/ui/skeleton"
import { paths } from "@/config/paths"
import { useNow } from "@/hooks/use-now"
import { useWhoami } from "@/lib/api/auth/get-whoami"
import { useDevices } from "@/lib/api/devices/get-devices"
import { cn } from "@/lib/utils"
import type { Device } from "@/types/api"
import { formatAge } from "@/utils/format-time"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { useLivePlayer } from "../hooks/use-live-player"
import {
  DEVICE_STATE,
  formatFrameRate,
  lastReportAt,
} from "../utils/sensor-format"

import { LiveStage } from "./live-player"
import { GroundNodeGlyph, StateText } from "./sensor-glyph"
import { SectionLoadError, SectionMessage } from "./sensors-section"

const TILE_CLASS =
  "@container flex w-full max-w-[max(22rem,calc((100svh-20rem)*1.25))] flex-col"

type Cell = { label: string; value: string; abnormal?: boolean }

function Cells({ cells }: { cells: readonly Cell[] }) {
  return (
    <dl className="grid grid-cols-2 gap-x-4 gap-y-3 pt-3 @md:grid-cols-4">
      {cells.map(({ label, value, abnormal }) => (
        <div key={label} className="flex min-w-0 flex-col gap-1">
          <dt className="truncate text-[13px] leading-4 text-text-2">
            {label}
          </dt>
          <dd
            className={cn(
              "text-[15px] leading-[18px]",
              abnormal ? "text-stale-label" : "text-text-1"
            )}
          >
            {value}
          </dd>
        </div>
      ))}
    </dl>
  )
}

const reportAge = (device: Device, now: number) => {
  const at = lastReportAt(device)
  return at ? formatAge(now - Date.parse(at)) : "Never"
}

function nodeCells(device: Device, now: number, canSeeDiagnostics: boolean) {
  const silent = device.state === "offline" || device.state === "degraded"
  const cells: Cell[] = [
    { label: "Last report", value: reportAge(device, now), abnormal: silent },
  ]
  const status = canSeeDiagnostics ? device.status : null
  if (status) {
    cells.push(
      {
        label: "Frame rate",
        value: silent ? "—" : formatFrameRate(status.fps),
      },
      {
        label: "Queue",
        value: String(status.queue_pending),
        abnormal: status.queue_pending > 0 && status.link !== "up",
      }
    )
  }
  cells.push({ label: "Flagged, 24 h", value: String(device.evidence_24h) })
  return cells
}

function TilePreview({ device }: { device: Device }) {
  const player = useLivePlayer(device)
  return (
    <LiveStage
      device={device}
      player={player}
      variant="tile"
      className="w-full rounded-[2px] outline outline-1 outline-transparent transition-[outline-color] duration-[110ms] group-hover:outline-ops-chalk motion-reduce:transition-none"
    />
  )
}

function NodeTile({
  device,
  now,
  canSeeDiagnostics,
}: {
  device: Device
  now: number
  canSeeDiagnostics: boolean
}) {
  const label = device.label ?? device.device_id
  const revoked = device.state === "revoked"
  const body = (
    <>
      {revoked ? (
        <div className="flex aspect-[5/4] w-full items-center justify-center rounded-[2px] border border-hairline text-[15px] leading-[18px] text-text-2">
          <StateText reading={DEVICE_STATE.revoked} />
        </div>
      ) : (
        <TilePreview device={device} />
      )}
      <div className="flex items-center gap-2 border-b border-hairline/60 pt-3 pb-2.5">
        <GroundNodeGlyph />
        <span className="truncate text-[17px] leading-[22px] font-bold text-text-1">
          {label}
        </span>
        {device.label && (
          <span className="ml-auto shrink-0 text-[15px] leading-[18px] text-text-2">
            {device.device_id}
          </span>
        )}
      </div>
      <Cells cells={nodeCells(device, now, canSeeDiagnostics)} />
    </>
  )
  if (revoked)
    return (
      <li aria-label={label} className={TILE_CLASS}>
        {body}
      </li>
    )
  return (
    <li aria-label={label} className={TILE_CLASS}>
      <Link
        to={paths.camera.getHref(device.device_id)}
        aria-label={`Live view, ${label}`}
        className="group flex flex-col rounded-[2px] outline-none focus-visible:outline focus-visible:outline-2 focus-visible:outline-offset-4 focus-visible:outline-primary"
      >
        {body}
      </Link>
    </li>
  )
}

export function NodeTiles({ className }: { className?: string }) {
  const devices = useDevices()
  const whoami = useWhoami()
  const now = useNow()
  const showSkeleton = useDelayedFlag(devices.isPending)
  const canSeeDiagnostics = whoami.data?.can_review === true
  const list = devices.data ?? []
  const live = list.filter((device) => device.state === "online").length

  return (
    <section aria-labelledby="ground-nodes-title" className={className}>
      <div className="flex h-12 items-center justify-between">
        <h2
          id="ground-nodes-title"
          className="text-[15px] leading-[18px] font-bold text-text-1"
        >
          Ground nodes
        </h2>
        {list.length > 0 && (
          <span className="text-[13px] leading-4 text-text-2">
            {live} of {list.length} live
          </span>
        )}
      </div>
      {devices.isError && !devices.data && (
        <SectionLoadError onRetry={() => void devices.refetch()}>
          Ground node status could not be loaded.
        </SectionLoadError>
      )}
      {devices.data?.length === 0 && (
        <SectionMessage>No ground nodes registered.</SectionMessage>
      )}
      {showSkeleton && (
        <Skeleton className="aspect-[5/4] w-full max-w-[28rem] rounded-[2px] bg-surface-2" />
      )}
      {list.length > 0 && (
        <ul
          aria-label="Ground nodes"
          className="grid grid-cols-[repeat(auto-fit,minmax(min(100%,22rem),1fr))] gap-6"
        >
          {list.map((device) => (
            <NodeTile
              key={device.device_id}
              device={device}
              now={now}
              canSeeDiagnostics={canSeeDiagnostics}
            />
          ))}
        </ul>
      )}
    </section>
  )
}
