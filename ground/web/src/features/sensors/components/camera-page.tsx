import { ChevronLeft } from "lucide-react"
import type { ReactNode } from "react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { paths } from "@/config/paths"
import { useDevices } from "@/lib/api/devices/get-devices"
import type { Device } from "@/types/api"

import { useDelayedFlag } from "../hooks/use-delayed-flag"
import { DEVICE_STATE } from "../utils/sensor-format"

import { LivePlayer } from "./live-player"
import { LiveTelemetry } from "./live-telemetry"
import { RecentDetections } from "./recent-detections"
import { GroundNodeGlyph, StateText } from "./sensor-glyph"
import { SectionLoadError } from "./sensors-section"

function BackToSensors() {
  return (
    <Button
      asChild
      variant="ghost"
      className="h-8 gap-1 rounded-[2px] px-0 text-[15px] leading-[18px] text-text-2 hover:bg-transparent hover:text-text-1 dark:hover:bg-transparent"
    >
      <Link to={paths.sensors.getHref()}>
        <ChevronLeft className="size-4" strokeWidth={1.5} />
        Sensors
      </Link>
    </Button>
  )
}

function CameraHeader({ children }: { children?: ReactNode }) {
  return (
    <header className="flex h-16 shrink-0 items-center gap-6 border-b border-hairline px-8">
      <BackToSensors />
      <div aria-hidden className="h-6 w-px bg-hairline" />
      {children}
    </header>
  )
}

function CameraView({ device }: { device: Device }) {
  return (
    <>
      <CameraHeader>
        <div className="flex min-w-0 items-center gap-2">
          <GroundNodeGlyph />
          <h1 className="truncate text-[21px] leading-[26px] font-bold text-text-1">
            {device.label ?? device.device_id}
          </h1>
          {device.label && (
            <span className="shrink-0 text-[13px] leading-4 text-text-2">
              {device.device_id}
            </span>
          )}
        </div>
        <span className="ml-auto text-[15px] leading-[18px]">
          <StateText reading={DEVICE_STATE[device.state]} />
        </span>
      </CameraHeader>
      <div className="grid grid-cols-[minmax(0,880px)_280px] gap-8 px-8 pt-6">
        <LivePlayer device={device} layout="page" />
        <LiveTelemetry device={device} />
      </div>
      <div className="px-8 pt-6 pb-8">
        <RecentDetections deviceId={device.device_id} />
      </div>
    </>
  )
}

function CameraMessage({ children }: { children: ReactNode }) {
  return (
    <>
      <CameraHeader />
      <div className="px-8 pt-6">{children}</div>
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
          <Skeleton className="aspect-video w-[880px] max-w-full rounded-[2px] bg-surface-2" />
        </CameraMessage>
      )}
    </div>
  )
}
