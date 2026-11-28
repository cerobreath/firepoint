import { lazy, Suspense, useRef, useState } from "react"

import { Badge } from "@/components/ui/badge"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"
import type { Evidence } from "@/types/api"
import { isAccessObstruction } from "@/utils/passability"

import { formatUncertainty } from "../utils/coordinates"
import {
  accessSite,
  corridorName,
  evidenceValue,
  groundMeasures,
  groundSource,
  groundVerdict,
  type GroundCrop,
  groundCropsNewestFirst,
  groupGroundEvidence,
  hasCrop,
  isGround,
  isRelativeContrast,
  kindLabel,
  LANE_OF_SENSOR,
  newestFirst,
  type PositionSource,
  positionSource,
  relativeContrast,
  relativeContrastNote,
  staticSeconds,
} from "../utils/evidence-format"
import { formatObservedAt, formatUtcClock } from "../utils/timeline"

import { type CropExpiredHandler, EvidenceCrop } from "./evidence-crop"
import { SensorGlyph } from "./glyphs"

const CropLightbox = lazy(() =>
  import("./crop-lightbox").then((module) => ({
    default: module.CropLightbox,
  }))
)

function SatelliteRow({ evidence }: { evidence: Evidence }) {
  return (
    <li className="flex gap-2 pt-0.5">
      <SensorGlyph lane={LANE_OF_SENSOR[evidence.sensor]} className="mt-0.5" />
      <div className="flex min-w-0 flex-1 flex-col">
        <div className="flex items-baseline justify-between gap-2">
          <span className="truncate text-[15px] leading-[18px] text-text-1">
            {kindLabel(evidence)}
          </span>
          <span className="shrink-0 text-[13px] leading-[18px] text-text-1">
            {evidenceValue(evidence)}
          </span>
        </div>
        <span className="text-xs leading-4 text-text-2">
          {formatObservedAt(evidence.observed_at)}
        </span>
      </div>
    </li>
  )
}

function RelativeContrast({ evidence }: { evidence: Evidence }) {
  const note = relativeContrastNote(evidence)
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span
          tabIndex={0}
          className="w-fit text-[13px] leading-4 text-text-1 underline decoration-hairline-strong decoration-dotted underline-offset-2 outline-none focus-visible:ring-1 focus-visible:ring-ring"
        >
          <span>{relativeContrast(evidence)}</span>
          <span className="sr-only">. {note}</span>
        </span>
      </TooltipTrigger>
      <TooltipContent side="bottom">{note}</TooltipContent>
    </Tooltip>
  )
}

function PositionSourceBadge({ source }: { source: PositionSource }) {
  const badge = (
    <Badge
      variant="outline"
      tabIndex={source.siteName ? 0 : undefined}
      className="h-4 rounded-[2px] border-hairline-strong px-1 text-[11px] font-normal text-text-2"
    >
      <span>{source.label}</span>
      {source.siteName && <span className="sr-only">, {source.siteName}</span>}
    </Badge>
  )
  if (!source.siteName) return badge
  return (
    <Tooltip>
      <TooltipTrigger asChild>{badge}</TooltipTrigger>
      <TooltipContent side="bottom">{source.siteName}</TooltipContent>
    </Tooltip>
  )
}

function GroundPosition({ evidence }: { evidence: Evidence }) {
  const source = positionSource(evidence)
  return (
    <span className="flex items-center gap-1.5 pt-0.5 text-xs leading-4 text-text-2">
      <span>Position {formatUncertainty(evidence.position_uncertainty_m)}</span>
      {source && <PositionSourceBadge source={source} />}
    </span>
  )
}

type GroundRowProps = {
  lead: Evidence
  count: number
  onCropExpired: CropExpiredHandler
  onOpenCrop: (crop: GroundCrop, trigger: HTMLElement) => void
}

const formatDistance = (meters: number) =>
  meters >= 1000
    ? `${(meters / 1000).toFixed(1)} km`
    : `${Math.round(meters)} m`

function AccessDetails({ evidence }: { evidence: Evidence }) {
  const corridor = corridorName(evidence)
  const seconds = staticSeconds(evidence)
  const site = accessSite(evidence)
  return (
    <>
      {corridor && (
        <span className="pt-1 text-sm leading-[18px] text-text-1">
          {corridor}
        </span>
      )}
      {seconds !== null && (
        <span className="text-[13px] leading-4 text-text-1">
          Static {Math.round(seconds)} s
        </span>
      )}
      {site && (
        <span className="text-[13px] leading-4 text-text-1">
          {site.name}
          {site.distanceM !== null && (
            <span className="text-text-2">
              {" "}
              · {formatDistance(site.distanceM)}
            </span>
          )}
        </span>
      )}
      <GroundPosition evidence={evidence} />
    </>
  )
}

function GroundRow({ lead, count, onCropExpired, onOpenCrop }: GroundRowProps) {
  const access = isAccessObstruction(lead)
  const verdict = access ? null : groundVerdict(lead)
  const measures = access ? null : groundMeasures(lead)
  const earlier = count - 1
  return (
    <li className="flex gap-3 border-t border-hairline pt-1.5">
      {hasCrop(lead) ? (
        <EvidenceCrop
          key={lead.crop_url}
          evidence={lead}
          onExpired={onCropExpired}
          onOpen={(trigger) => onOpenCrop(lead, trigger)}
        />
      ) : (
        <div className="flex h-[90px] w-[120px] shrink-0 items-center justify-center rounded-[2px] border border-hairline text-[13px] text-text-2">
          No crop
        </div>
      )}
      <div className="flex min-w-0 flex-1 flex-col">
        <span className="flex items-center gap-2 text-[15px] leading-[18px] text-text-1">
          <SensorGlyph lane="ground" />
          {kindLabel(lead)}
        </span>
        {verdict && (
          <span className="pt-1 text-sm leading-[18px] text-text-1">
            {verdict}
          </span>
        )}
        {measures && (
          <span className="text-[13px] leading-4 text-text-1">{measures}</span>
        )}
        {access ? (
          <AccessDetails evidence={lead} />
        ) : (
          <>
            {isRelativeContrast(lead) && <RelativeContrast evidence={lead} />}
            <GroundPosition evidence={lead} />
          </>
        )}
        <span className="truncate pt-0.5 text-xs leading-4 text-text-2">
          {groundSource(lead)} · {formatUtcClock(lead.observed_at)}
          {earlier > 0 && ` · ${earlier} earlier`}
        </span>
      </div>
    </li>
  )
}

type EvidenceListProps = {
  evidence: Evidence[]
  onCropExpired: CropExpiredHandler
}

export function EvidenceList({ evidence, onCropExpired }: EvidenceListProps) {
  const satellite = newestFirst(evidence.filter((item) => !isGround(item)))
  const ground = groupGroundEvidence(evidence.filter(isGround))
  const crops = groundCropsNewestFirst(evidence)
  const [viewer, setViewer] = useState<{ index: number; open: boolean } | null>(
    null
  )
  const returnFocus = useRef<HTMLElement | null>(null)

  const openCrop = (crop: GroundCrop, trigger: HTMLElement) => {
    returnFocus.current = trigger
    const index = crops.findIndex(
      (item) => item.evidence_id === crop.evidence_id
    )
    setViewer({ index: Math.max(0, index), open: true })
  }

  return (
    <ul aria-label="Evidence list" className="flex flex-col">
      {satellite.map((item) => (
        <SatelliteRow key={item.evidence_id} evidence={item} />
      ))}
      {ground.map(({ lead, count }) => (
        <GroundRow
          key={lead.evidence_id}
          lead={lead}
          count={count}
          onCropExpired={onCropExpired}
          onOpenCrop={openCrop}
        />
      ))}
      {viewer && (
        <Suspense fallback={null}>
          <CropLightbox
            crops={crops}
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
    </ul>
  )
}
