import { Button } from "@/components/ui/button"
import type { GroundCrop } from "@/utils/ground-evidence"

import { useThermalEvidence } from "../hooks/use-thermal-evidence"
import type { ThermalNotice } from "../stores/notification-center"
import {
  formatClockMinutes,
  hitsLabel,
  THERMAL_FALLBACK_LABEL,
  thermalSummary,
} from "../utils/notification-format"

import { ThermalThumbnail } from "./thermal-thumbnail"

export type CropOpenHandler = (crop: GroundCrop, trigger: HTMLElement) => void

type ThermalToastProps = {
  notice: ThermalNotice
  onShow: () => void
  onOpenCrop: CropOpenHandler
}

export function ThermalToast({
  notice,
  onShow,
  onOpenCrop,
}: ThermalToastProps) {
  const { evidence, loading, onCropExpired } = useThermalEvidence(
    notice.lastEvidenceId
  )
  const summary = evidence
    ? thermalSummary(evidence)
    : { label: THERMAL_FALLBACK_LABEL, detail: null }
  return (
    <div className="flex min-h-14 w-80 items-center gap-2.5 rounded-[2px] border border-hairline bg-surface-2 py-2 pr-3.5 pl-2 font-sans text-text-1">
      <ThermalThumbnail
        key={evidence?.crop_url ?? "no-crop"}
        evidence={evidence}
        loading={loading}
        onExpired={onCropExpired}
        onOpen={onOpenCrop}
      />
      <div className="flex min-w-0 flex-1 flex-col gap-0.5">
        <span className="truncate text-[15px] leading-[18px]">
          {summary.label}
        </span>
        {summary.detail && (
          <span className="truncate text-[13px] leading-4 text-text-1">
            {summary.detail}
          </span>
        )}
        <span className="truncate text-[13px] leading-4 text-text-2">
          {notice.device} · {hitsLabel(notice.count)} ·{" "}
          {formatClockMinutes(notice.at)}
        </span>
      </div>
      <Button
        variant="ghost"
        onClick={onShow}
        className="h-6 rounded-[2px] px-0 text-[15px] leading-[18px] font-bold text-primary hover:bg-transparent hover:text-primary hover:underline dark:hover:bg-transparent"
      >
        Show
      </Button>
    </div>
  )
}
