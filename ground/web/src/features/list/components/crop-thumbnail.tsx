import { type SyntheticEvent, useState } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"
import { type GroundCrop, groundCropAlt } from "@/utils/ground-evidence"

const THUMBNAIL = "h-6 w-8 shrink-0 rounded-[2px] border border-hairline"

type CropState = "showing" | "reloading" | "unavailable"

const PLACEHOLDER_TEXT: Record<Exclude<CropState, "showing">, string> = {
  reloading: "Image expired, reloading",
  unavailable: "Image unavailable",
}

const keepFromRow = (event: SyntheticEvent) => event.stopPropagation()

type CropThumbnailProps = {
  crop: GroundCrop
  onOpen: (trigger: HTMLElement) => void
  onExpired: (evidenceId: string) => boolean
}

export function CropThumbnail({ crop, onOpen, onExpired }: CropThumbnailProps) {
  const [state, setState] = useState<CropState>("showing")

  if (state !== "showing")
    return (
      <span
        aria-live={state === "reloading" ? "polite" : undefined}
        title={PLACEHOLDER_TEXT[state]}
        className={cn(
          THUMBNAIL,
          "flex items-center justify-center bg-surface-2 text-[11px] leading-3 text-text-2"
        )}
      >
        {state === "reloading" ? "…" : "—"}
        <span className="sr-only">{PLACEHOLDER_TEXT[state]}</span>
      </span>
    )

  const alt = groundCropAlt(crop)
  return (
    <Button
      variant="ghost"
      aria-label={`Open ${alt}`}
      onClick={(event) => {
        event.stopPropagation()
        onOpen(event.currentTarget)
      }}
      onKeyDown={keepFromRow}
      className={cn(
        THUMBNAIL,
        "block cursor-zoom-in overflow-hidden bg-black p-0 hover:bg-black hover:outline hover:outline-1 hover:outline-primary focus-visible:outline focus-visible:outline-1 focus-visible:outline-primary dark:hover:bg-black"
      )}
    >
      <img
        src={crop.crop_url}
        alt={alt}
        width={32}
        height={24}
        loading="lazy"
        decoding="async"
        onError={() =>
          setState(onExpired(crop.evidence_id) ? "reloading" : "unavailable")
        }
        className="size-full object-cover"
      />
    </Button>
  )
}
