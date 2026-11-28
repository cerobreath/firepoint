import { lazy, Suspense, useRef, useState } from "react"
import { Link } from "react-router"

import { Button } from "@/components/ui/button"
import { paths } from "@/config/paths"
import { useCropRefresh } from "@/hooks/use-crop-refresh"
import { useCandidates } from "@/lib/api/candidates/get-candidates"
import { cn } from "@/lib/utils"
import type { Device, Evidence } from "@/types/api"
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

import { ReviewGlyph } from "./sensor-glyph"

const ImageLightbox = lazy(() =>
  import("@/lib/image-lightbox").then((module) => ({
    default: module.ImageLightbox,
  }))
)

const TILE = "h-16 w-20 shrink-0 rounded-[2px] border border-hairline"

const STATUS_TEXT = {
  pending_review: "to review",
  confirmed: "confirmed",
  rejected: "rejected",
} as const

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
          "flex items-center justify-center bg-black px-1 text-center text-[12px] leading-4 text-text-2"
        )}
      >
        {hasCrop(evidence) ? "Unavailable" : "No crop"}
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
        "cursor-zoom-in overflow-hidden bg-black p-0 hover:bg-black hover:outline hover:outline-1 hover:outline-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-primary dark:hover:bg-black"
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
    </Button>
  )
}

type DetectionItemProps = {
  detection: DeviceDetection
  newest: boolean
  onOpenCrop: (evidenceId: string, trigger: HTMLElement) => void
  onCropExpired: (evidenceId: string) => boolean
}

function DetectionItem({
  detection,
  newest,
  onOpenCrop,
  onCropExpired,
}: DetectionItemProps) {
  const { evidence, candidateKey, rank, status, siteName } = detection
  const label = groundVerdict(evidence) ?? kindLabel(evidence)
  const clock = formatClockUtc(evidence.observed_at)
  const target = [formatRank(rank), siteName].filter(Boolean).join(" ")
  return (
    <li
      className={cn(
        "flex gap-3 border-b border-hairline/60 px-4 py-3",
        newest && "bg-surface-2"
      )}
    >
      <CropTile
        key={evidence.crop_url ?? evidence.evidence_id}
        evidence={evidence}
        onOpen={(trigger) => onOpenCrop(evidence.evidence_id, trigger)}
        onExpired={onCropExpired}
      />
      <div className="flex min-w-0 flex-col justify-center gap-1.5">
        <p className="flex items-baseline gap-2.5">
          <span
            className={cn(
              "text-[15px] leading-[18px] text-text-1",
              newest && "font-bold"
            )}
          >
            {clock.replace(" UTC", "")}
          </span>
          <span className="truncate text-[13px] leading-4 text-text-2">
            {label}
          </span>
        </p>
        <Link
          to={paths.dashboard.getHref({ candidate: candidateKey })}
          aria-label={`Show detection ${formatRank(rank)} on the map, ${label}, ${clock}`}
          className="flex min-w-0 items-center gap-1.5 rounded-[2px] text-[13px] leading-4 text-text-1 outline-none hover:underline focus-visible:underline"
        >
          <ReviewGlyph status={status} />
          <span className="truncate">{target}</span>
          <span className="sr-only">, {STATUS_TEXT[status]}</span>
        </Link>
      </div>
    </li>
  )
}

const lightboxImage = (crop: GroundCrop) => ({
  src: crop.crop_url,
  alt: cropAlt(crop),
  title: cropTitle(crop, formatUtcDayTime(crop.observed_at)),
  description: cropDescription(crop),
})

export function RecentDetections({
  device,
  className,
}: {
  device: Device
  className?: string
}) {
  const deviceId = device.device_id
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
    <section
      aria-labelledby={`${deviceId}-flagged`}
      className={cn("flex flex-col", className)}
    >
      <div className="flex h-12 shrink-0 items-center justify-between px-4">
        <h2
          id={`${deviceId}-flagged`}
          className="text-[15px] leading-[18px] font-bold text-text-1"
        >
          Flagged
        </h2>
        <span className="text-[13px] leading-4 text-text-2">
          {device.evidence_24h} in 24 h
        </span>
      </div>
      {candidates.isError && !candidates.data && (
        <p className="px-4 text-[13px] leading-4 text-text-2">
          Detections could not be loaded.
        </p>
      )}
      {candidates.data && detections.length === 0 && (
        <p className="px-4 text-[13px] leading-4 text-text-2">
          Nothing flagged by this node in the current queue.
        </p>
      )}
      {detections.length > 0 && (
        <ul
          aria-label={`Recent detections from ${deviceId}`}
          className="min-h-0 overflow-y-auto"
        >
          {detections.map((detection, index) => (
            <DetectionItem
              key={detection.evidence.evidence_id}
              detection={detection}
              newest={index === 0}
              onOpenCrop={openCrop}
              onCropExpired={onCropExpired}
            />
          ))}
        </ul>
      )}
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
    </section>
  )
}
