import { useState } from "react"

import { Button } from "@/components/ui/button"
import {
  Dialog,
  DialogContent,
  DialogDescription,
  DialogTitle,
  DialogTrigger,
} from "@/components/ui/dialog"
import type { Evidence } from "@/types/api"

import {
  groundSource,
  groundVerdict,
  kindLabel,
} from "../utils/evidence-format"
import { formatUtcClock } from "../utils/timeline"

export type CropExpiredHandler = (evidenceId: string) => boolean

type CropState = "showing" | "reloading" | "unavailable"

const CROP_FRAME =
  "flex h-[72px] w-24 shrink-0 items-center justify-center rounded-[2px] border border-hairline px-1 text-center text-[13px] leading-4 text-text-2"

const cropCaption = (evidence: Evidence) =>
  [
    kindLabel(evidence),
    groundSource(evidence),
    `${formatUtcClock(evidence.observed_at)} UTC`,
    groundVerdict(evidence),
  ]
    .filter((part): part is string => part !== null)
    .join(" · ")

type EvidenceCropProps = {
  evidence: Evidence & { crop_url: string }
  onExpired: CropExpiredHandler
}

export function EvidenceCrop({ evidence, onExpired }: EvidenceCropProps) {
  const [state, setState] = useState<CropState>("showing")
  const caption = cropCaption(evidence)
  const alt = `Thermal crop, ${groundSource(evidence)} ${formatUtcClock(evidence.observed_at)} UTC`

  if (state === "reloading")
    return (
      <div aria-live="polite" className={CROP_FRAME}>
        Image expired, reloading…
      </div>
    )
  if (state === "unavailable")
    return <div className={CROP_FRAME}>Image unavailable</div>

  return (
    <Dialog>
      <DialogTrigger asChild>
        <Button
          variant="ghost"
          aria-label={`Enlarge ${alt}`}
          className="h-[72px] w-24 shrink-0 rounded-[2px] border border-hairline p-0 hover:border-hairline-strong hover:bg-transparent dark:hover:bg-transparent"
        >
          <img
            src={evidence.crop_url}
            alt={alt}
            onError={() =>
              setState(
                onExpired(evidence.evidence_id) ? "reloading" : "unavailable"
              )
            }
            className="size-full rounded-[2px] object-cover"
          />
        </Button>
      </DialogTrigger>
      <DialogContent className="w-auto max-w-[min(640px,calc(100%-2rem))] gap-3 rounded-[2px] border border-hairline-strong bg-surface-1 p-3 text-text-1 shadow-none ring-0 sm:max-w-[min(640px,calc(100%-2rem))]">
        <DialogTitle className="sr-only">Thermal crop</DialogTitle>
        <img
          src={evidence.crop_url}
          alt={alt}
          className="h-auto w-full max-w-[640px] rounded-[2px]"
        />
        <DialogDescription className="pr-8 text-[13px] leading-4 text-text-2">
          {caption}
        </DialogDescription>
      </DialogContent>
    </Dialog>
  )
}
