import { ZoomIn } from "lucide-react"
import { lazy, Suspense, useRef, useState } from "react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { paths } from "@/config/paths"
import { useCropRefresh } from "@/hooks/use-crop-refresh"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { cn } from "@/lib/utils"
import type { Evidence } from "@/types/api"
import { formatUtcDayTime } from "@/utils/format-time"
import {
  cropDescription,
  cropTitle,
  type GroundCrop,
  groundVerdict,
  hasCrop,
  kindLabel,
} from "@/utils/ground-evidence"

import {
  type DeviceDetection,
  formatClockUtc,
  formatRank,
  recentDeviceDetections,
} from "../utils/device-detections"

import { SensorsSection } from "./sensors-section"

const ImageLightbox = lazy(() =>
  import("@/lib/image-lightbox").then((module) => ({
    default: module.ImageLightbox,
  }))
)

const TILE = "h-[90px] w-[120px] shrink-0 rounded-[2px] border border-hairline"

const cropAlt = (evidence: Evidence) =>
  `Thermal crop, ${evidence.device_id ?? evidence.source} ${formatClockUtc(evidence.observed_at)}`

type CropTileProps = {
  evidence: Evidence
  onOpen: (trigger: HTMLElement) => void
  onExpired: (evidenceId: string) => boolean
}

function CropTile({ evidence, onOpen, onExpired }: CropTileProps) {
  const [failed, setFailed] = useState(false)
  if (!hasCrop(evidence) || failed)
    return (
      <div
        className={cn(
          TILE,
          "flex items-center justify-center px-1 text-center text-[13px] leading-4 text-text-2"
        )}
      >
        {hasCrop(evidence) ? "Image unavailable" : "No crop"}
      </div>
    )
  const alt = cropAlt(evidence)
  return (
    <Button
      variant="ghost"
      aria-label={`Open ${alt}`}
      onClick={(event) => onOpen(event.currentTarget)}
      className={cn(
        TILE,
        "group relative cursor-zoom-in overflow-hidden p-0 hover:bg-transparent hover:outline hover:outline-1 hover:outline-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-primary dark:hover:bg-transparent"
      )}
    >
      <img
        src={evidence.crop_url}
        alt={alt}
        onError={() => {
          onExpired(evidence.evidence_id)
          setFailed(true)
        }}
        className="size-full object-cover"
      />
      <span
        aria-hidden
        className="absolute right-1 bottom-1 flex items-center gap-1 rounded-[2px] bg-surface-0/80 px-1 text-[13px] leading-4 text-text-1 opacity-0 transition-opacity duration-[110ms] group-hover:opacity-100 group-focus-visible:opacity-100 motion-reduce:transition-none"
      >
        <ZoomIn className="size-3" strokeWidth={1.5} />
        Open
      </span>
    </Button>
  )
}

type DetectionItemProps = {
  detection: DeviceDetection
  onOpenCrop: (evidenceId: string, trigger: HTMLElement) => void
  onCropExpired: (evidenceId: string) => boolean
}

function DetectionItem({
  detection,
  onOpenCrop,
  onCropExpired,
}: DetectionItemProps) {
  const { evidence, candidateKey, rank } = detection
  const label = groundVerdict(evidence) ?? kindLabel(evidence)
  const clock = formatClockUtc(evidence.observed_at)
  return (
    <li className="flex w-[120px] shrink-0 flex-col gap-1.5">
      <CropTile
        key={evidence.crop_url ?? evidence.evidence_id}
        evidence={evidence}
        onOpen={(trigger) => onOpenCrop(evidence.evidence_id, trigger)}
        onExpired={onCropExpired}
      />
      <Link
        to={paths.dashboard.getHref({ candidate: candidateKey })}
        aria-label={`Show detection ${formatRank(rank)} on the map, ${label}, ${clock}`}
        className="flex flex-col gap-0.5 rounded-[2px] outline-none hover:underline focus-visible:underline"
      >
        <span className="text-[13px] leading-4 text-text-1">
          {formatRank(rank)} · {clock}
        </span>
        <span className="truncate text-[13px] leading-4 text-text-2">
          {label}
        </span>
      </Link>
    </li>
  )
}

const lightboxImage = (crop: GroundCrop) => ({
  src: crop.crop_url,
  alt: cropAlt(crop),
  title: cropTitle(crop, formatUtcDayTime(crop.observed_at)),
  description: cropDescription(crop),
})

export function RecentDetections({ deviceId }: { deviceId: string }) {
  const candidates = useCandidates()
  const onCropExpired = useCropRefresh(candidates.refetch)
  const detections = recentDeviceDetections(
    candidates.data?.features ?? [],
    deviceId
  )
  const crops = detections
    .map((detection) => detection.evidence)
    .filter(hasCrop)
  const [viewer, setViewer] = useState<{ index: number; open: boolean } | null>(
    null
  )
  const returnFocus = useRef<HTMLElement | null>(null)

  const openCrop = (evidenceId: string, trigger: HTMLElement) => {
    returnFocus.current = trigger
    const index = crops.findIndex((crop) => crop.evidence_id === evidenceId)
    setViewer({ index: Math.max(0, index), open: true })
  }

  return (
    <SensorsSection title="Recent detections">
      <div className="mt-3 min-h-[128px]">
        {candidates.isError && !candidates.data && (
          <p className="text-[13px] leading-4 text-text-2">
            Detections could not be loaded.
          </p>
        )}
        {candidates.data && detections.length === 0 && (
          <p className="text-[13px] leading-4 text-text-2">
            No detections from this node in the current queue.
          </p>
        )}
        {detections.length > 0 && (
          <ul
            aria-label={`Recent detections from ${deviceId}`}
            className="flex gap-4 overflow-x-auto pb-1"
          >
            {detections.map((detection) => (
              <DetectionItem
                key={detection.evidence.evidence_id}
                detection={detection}
                onOpenCrop={openCrop}
                onCropExpired={onCropExpired}
              />
            ))}
          </ul>
        )}
      </div>
      {viewer && (
        <Suspense fallback={null}>
          <ImageLightbox
            images={crops.map(lightboxImage)}
            index={viewer.index}
            open={viewer.open}
            onIndexChange={(index) =>
              setViewer((current) => current && { ...current, index })
            }
            onClose={() =>
              setViewer((current) => current && { ...current, open: false })
            }
            onClosed={() => returnFocus.current?.focus()}
          />
        </Suspense>
      )}
    </SensorsSection>
  )
}
