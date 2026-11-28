import type { Evidence } from "@/types/api"

import {
  evidenceValue,
  groundMeasures,
  groundSource,
  groundVerdict,
  groupGroundEvidence,
  isGround,
  kindLabel,
  LANE_OF_SENSOR,
  newestFirst,
} from "../utils/evidence-format"
import { formatObservedAt, formatUtcClock } from "../utils/timeline"

import { type CropExpiredHandler, EvidenceCrop } from "./evidence-crop"
import { SensorGlyph } from "./glyphs"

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

const hasCrop = (
  evidence: Evidence
): evidence is Evidence & { crop_url: string } => evidence.crop_url !== null

type GroundRowProps = {
  lead: Evidence
  count: number
  onCropExpired: CropExpiredHandler
}

function GroundRow({ lead, count, onCropExpired }: GroundRowProps) {
  const verdict = groundVerdict(lead)
  const measures = groundMeasures(lead)
  const earlier = count - 1
  return (
    <li className="flex gap-3 border-t border-hairline pt-1.5">
      {hasCrop(lead) ? (
        <EvidenceCrop
          key={lead.crop_url}
          evidence={lead}
          onExpired={onCropExpired}
        />
      ) : (
        <div className="flex h-[72px] w-24 shrink-0 items-center justify-center rounded-[2px] border border-hairline text-[13px] text-text-2">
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
        />
      ))}
    </ul>
  )
}
