import { Button } from "@/components/ui/button"
import { useCandidate } from "@/lib/api/candidates/get-candidate"

import { type Arrival, bestRanked } from "../utils/detection-banner-policy"
import { detectionTitle, formatSensorList } from "../utils/notification-format"

import { BannerFrame, PendingGlyph } from "./banner-frame"

const TEXT_BUTTON_CLASS =
  "h-6 rounded-[2px] px-0 text-[15px] leading-[18px] font-bold text-primary hover:bg-transparent hover:text-primary hover:underline dark:hover:bg-transparent"

function SingleDetection({ arrival }: { arrival: Arrival }) {
  const candidate = useCandidate({ candidateKey: arrival.key })
  const properties = candidate.data?.properties
  return (
    <span className="flex min-w-0 items-center gap-2 whitespace-nowrap">
      <span>New detection ranked</span>
      <span>
        #{arrival.rank}
        {properties ? ":" : ""}
      </span>
      {properties && (
        <>
          <span className="truncate">{detectionTitle(properties)}</span>
          <span aria-hidden className="text-text-2">
            ·
          </span>
          <span className="text-text-2">
            {formatSensorList(properties.sensors)}
          </span>
        </>
      )}
    </span>
  )
}

type DetectionBannerProps = {
  arrivals: Arrival[]
  onShow: () => void
  onClose: () => void
}

export function DetectionBanner({
  arrivals,
  onShow,
  onClose,
}: DetectionBannerProps) {
  const best = bestRanked(arrivals) ?? arrivals[0]
  const more = arrivals.length - 1
  return (
    <BannerFrame
      label="New high-priority detection"
      glyph={<PendingGlyph />}
      bottomLineClassName="bg-status-pending"
      action={
        <Button
          variant="ghost"
          size="icon-xs"
          aria-label="Dismiss"
          onClick={onClose}
          className="size-6 rounded-[2px] text-[17px] leading-[21px] font-normal text-text-2 hover:bg-transparent dark:hover:bg-transparent"
        >
          ×
        </Button>
      }
    >
      <SingleDetection arrival={best} />
      {more > 0 && (
        <span className="shrink-0 whitespace-nowrap text-text-2">
          +{more} more
        </span>
      )}
      <Button variant="ghost" onClick={onShow} className={TEXT_BUTTON_CLASS}>
        Show
      </Button>
    </BannerFrame>
  )
}
