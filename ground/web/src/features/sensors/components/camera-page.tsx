import { ChevronLeft } from "lucide-react"
import type { ReactNode } from "react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { paths } from "@/config/paths"
import { useKeyBindings } from "@/hooks/use-key-bindings"
import { useDevices } from "@/lib/api/devices/get-devices"
import { KEYMAP } from "@/lib/keymap"
import type { Device } from "@/types/api"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { useFullscreen } from "../hooks/use-fullscreen"
import { useLivePlayer } from "../hooks/use-live-player"
import { useSnapshot } from "../hooks/use-snapshot"

import { ActivityTimeline } from "./activity-timeline"
import { LiveControls, LiveStage, LiveStateLine } from "./live-player"
import { LiveTelemetry } from "./live-telemetry"
import { RecentDetections } from "./recent-detections"
import { GroundNodeGlyph } from "./sensor-glyph"
import { SectionLoadError } from "./sensors-section"

const BUTTONS_IGNORE_SPACE = 'button, [role="button"], [role="link"], a'

function BackToSensors() {
  return (
    <Button
      asChild
      variant="ghost"
      className="h-8 shrink-0 gap-1 rounded-[2px] px-0 text-[15px] leading-[18px] text-text-2 hover:bg-transparent hover:text-text-1 dark:hover:bg-transparent pointer-coarse:h-[var(--touch-target)]"
    >
      <Link to={paths.sensors.getHref()}>
        <ChevronLeft className="size-4" strokeWidth={1.5} />
        Sensors
      </Link>
    </Button>
  )
}

function NodeTitle({ device }: { device: Device }) {
  return (
    <div className="flex min-w-0 items-center gap-2">
      <GroundNodeGlyph />
      <h1 className="truncate text-[17px] leading-[22px] font-bold text-text-1">
        {device.label ?? device.device_id}
      </h1>
      {device.label && (
        <span className="shrink-0 text-[15px] leading-[18px] text-text-2">
          {device.device_id}
        </span>
      )}
    </div>
  )
}

function CameraView({ device }: { device: Device }) {
  const player = useLivePlayer(device)
  const fullscreen = useFullscreen<HTMLDivElement>()
  const snapshot = useSnapshot(device.device_id)
  const canSnapshot = player.hasFrame && !snapshot.saving

  useKeyBindings([
    {
      keys: KEYMAP.fullScreen,
      run: fullscreen.toggle,
      when: () => fullscreen.supported,
    },
    {
      keys: KEYMAP.pauseLive,
      run: player.togglePause,
      when: () => player.canPause,
      ignoreInside: BUTTONS_IGNORE_SPACE,
    },
    {
      keys: KEYMAP.snapshot,
      run: () => void snapshot.save(),
      when: () => canSnapshot,
    },
  ])

  return (
    <section
      aria-label={`Live view, ${device.device_id}`}
      className="flex min-h-full flex-col xl:h-full"
    >
      <header className="flex shrink-0 flex-wrap items-center gap-x-4 gap-y-2 border-b border-hairline px-4 py-2 lg:h-12 lg:flex-nowrap lg:py-0">
        <BackToSensors />
        <div aria-hidden className="hidden h-6 w-px bg-hairline sm:block" />
        <NodeTitle device={device} />
        <div aria-hidden className="hidden h-6 w-px bg-hairline lg:block" />
        <div className="flex w-full flex-wrap items-center gap-x-4 gap-y-2 lg:w-auto lg:min-w-0 lg:flex-1 lg:flex-nowrap">
          <LiveStateLine player={player} className="min-w-0 flex-1" />
          <LiveControls
            player={player}
            canSnapshot={canSnapshot}
            onSnapshot={() => void snapshot.save()}
            fullscreen={fullscreen}
            className="w-full sm:w-auto"
          />
        </div>
      </header>
      <div className="flex min-h-0 flex-1 flex-col md:grid md:grid-cols-2 xl:flex xl:flex-row">
        <LiveStage
          device={device}
          player={player}
          variant="page"
          stageRef={fullscreen.ref}
          fullscreen={fullscreen.active}
          className="w-full md:col-span-2 xl:h-full xl:w-auto xl:max-w-[calc(100%-40rem)] xl:shrink-0"
        />
        <LiveTelemetry
          device={device}
          className="border-hairline md:border-r xl:w-80 xl:shrink-0 xl:overflow-y-auto xl:border-r-0 xl:border-l"
        />
        <RecentDetections
          device={device}
          className="border-t border-hairline bg-surface-1 md:border-t-0 xl:min-w-80 xl:flex-1 xl:border-l"
        />
      </div>
      <ActivityTimeline
        device={device}
        className="shrink-0 border-t border-hairline"
      />
    </section>
  )
}

function CameraMessage({ children }: { children: ReactNode }) {
  return (
    <>
      <header className="flex h-12 shrink-0 items-center gap-6 border-b border-hairline px-4">
        <BackToSensors />
      </header>
      <div className="px-4 pt-6">{children}</div>
    </>
  )
}

export function CameraPage({ deviceId }: { deviceId: string }) {
  const devices = useDevices()
  const showSkeleton = useDelayedFlag(devices.isPending)
  const device = devices.data?.find((item) => item.device_id === deviceId)

  return (
    <div className="h-full overflow-y-auto bg-surface-0">
      {device && <CameraView device={device} />}
      {!device && devices.isError && !devices.data && (
        <CameraMessage>
          <SectionLoadError onRetry={() => void devices.refetch()}>
            Ground node status could not be loaded.
          </SectionLoadError>
        </CameraMessage>
      )}
      {!device && devices.data && (
        <CameraMessage>
          <h1 className="text-[17px] leading-[22px] font-bold text-text-1">
            No ground node {deviceId}
          </h1>
          <p className="pt-2 text-[15px] leading-[18px] text-text-2">
            It may have been removed. The Sensors page lists every registered
            node.
          </p>
        </CameraMessage>
      )}
      {showSkeleton && (
        <CameraMessage>
          <Skeleton className="aspect-[5/4] w-[800px] max-w-full rounded-[2px] bg-surface-2" />
        </CameraMessage>
      )}
    </div>
  )
}
