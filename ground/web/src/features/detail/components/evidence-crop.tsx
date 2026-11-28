import { ZoomIn } from "lucide-react"
import { useState } from "react"

import { Button } from "@/components/ui/button"

import { type GroundCrop, groundSource } from "../utils/evidence-format"
import { formatUtcClock } from "../utils/timeline"

export type CropExpiredHandler = (evidenceId: string) => boolean

type CropState = "showing" | "reloading" | "unavailable"

const CROP_FRAME =
  "flex h-[90px] w-[120px] shrink-0 items-center justify-center rounded-[2px] border border-hairline px-1 text-center text-[13px] leading-4 text-text-2"

export const cropAlt = (evidence: GroundCrop) =>
  `Thermal crop, ${groundSource(evidence)} ${formatUtcClock(evidence.observed_at)} UTC`

type EvidenceCropProps = {
  evidence: GroundCrop
  onExpired: CropExpiredHandler
  onOpen: (trigger: HTMLElement) => void
}

export function EvidenceCrop({
  evidence,
  onExpired,
  onOpen,
}: EvidenceCropProps) {
  const [state, setState] = useState<CropState>("showing")
  const alt = cropAlt(evidence)

  if (state === "reloading")
    return (
      <div aria-live="polite" className={CROP_FRAME}>
        Image expired, reloading…
      </div>
    )
  if (state === "unavailable")
    return <div className={CROP_FRAME}>Image unavailable</div>

  return (
    <Button
      variant="ghost"
      aria-label={`Open ${alt}`}
      onClick={(event) => onOpen(event.currentTarget)}
      className="group relative h-[90px] w-[120px] shrink-0 cursor-zoom-in overflow-hidden rounded-[2px] border border-hairline p-0 hover:bg-transparent hover:outline hover:outline-1 hover:outline-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-primary dark:hover:bg-transparent"
    >
      <img
        src={evidence.crop_url}
        alt={alt}
        onError={() =>
          setState(
            onExpired(evidence.evidence_id) ? "reloading" : "unavailable"
          )
        }
        className="size-full object-cover"
      />
      <span
        aria-hidden
        className="absolute right-1 bottom-1 flex items-center gap-1 rounded-[2px] bg-surface-0/80 px-1 text-[13px] leading-4 text-text-1 opacity-0 transition-opacity duration-[110ms] group-hover:opacity-100 group-focus-visible:opacity-100"
      >
        <ZoomIn className="size-3" strokeWidth={1.5} />
        Open
      </span>
    </Button>
  )
}
