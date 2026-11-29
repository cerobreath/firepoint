import { useState } from "react"

import { Button } from "@/components/ui/button"
import { Skeleton } from "@/components/ui/skeleton"
import { cn } from "@/lib/utils"
import type { Evidence } from "@/types/api"
import {
  type GroundCrop,
  groundCropAlt,
  hasCrop,
} from "@/utils/ground-evidence"

const THUMBNAIL = "h-12 w-16 shrink-0 rounded-[2px] border border-hairline"
const PLACEHOLDER = cn(
  THUMBNAIL,
  "flex items-center justify-center bg-surface-1 px-0.5 text-center text-[11px] leading-3 text-text-2"
)

type CropState = "showing" | "reloading" | "unavailable"

type ThermalThumbnailProps = {
  evidence: Evidence | null
  loading: boolean
  onExpired: (evidenceId: string) => boolean
  onOpen: (crop: GroundCrop, trigger: HTMLElement) => void
}

export function ThermalThumbnail({
  evidence,
  loading,
  onExpired,
  onOpen,
}: ThermalThumbnailProps) {
  const [state, setState] = useState<CropState>("showing")

  if (!evidence)
    return loading ? (
      <Skeleton aria-hidden className={cn(THUMBNAIL, "bg-surface-1")} />
    ) : (
      <div className={PLACEHOLDER}>No image</div>
    )
  if (!hasCrop(evidence)) return <div className={PLACEHOLDER}>No crop</div>
  if (state === "reloading")
    return (
      <div aria-live="polite" className={PLACEHOLDER}>
        Reloading…
      </div>
    )
  if (state === "unavailable")
    return <div className={PLACEHOLDER}>Image unavailable</div>

  const alt = groundCropAlt(evidence)
  return (
    <Button
      variant="ghost"
      aria-label={`Open ${alt}`}
      onClick={(event) => onOpen(evidence, event.currentTarget)}
      className={cn(
        THUMBNAIL,
        "cursor-zoom-in overflow-hidden bg-black p-0 hover:bg-black hover:outline hover:outline-1 hover:outline-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-primary dark:hover:bg-black"
      )}
    >
      <img
        src={evidence.crop_url}
        alt={alt}
        width={64}
        height={48}
        loading="lazy"
        decoding="async"
        onError={() =>
          setState(
            onExpired(evidence.evidence_id) ? "reloading" : "unavailable"
          )
        }
        className="size-full object-cover"
      />
    </Button>
  )
}
