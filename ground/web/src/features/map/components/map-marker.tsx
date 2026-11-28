import { m } from "framer-motion"

import { Button } from "@/components/ui/button"
import { PULSE } from "@/lib/motion"
import { cn } from "@/lib/utils"
import type { AccessState, ReviewStatus } from "@/types/api"
import {
  ACCESS_GLYPH_PATH,
  ACCESS_MAP_STROKE,
  ACCESS_STATE_NAME,
} from "@/utils/passability"
import {
  STATUS_NAME,
  STATUS_SYMBOL_FILLED,
  STATUS_SYMBOL_PATH,
} from "@/utils/symbols"

import {
  clusterAccess,
  clusterLabel,
  isClusterDimmed,
  type MarkerCluster,
} from "../utils/marker-merge"

const MARKER_PX = 20
const LABEL_GAP_PX = 4
const RETICLE_PX = 52
const LABEL_ESTIMATE_PX = 64

const SYMBOL_COLOR: Record<ReviewStatus, string> = {
  pending_review: "stroke-map-pending",
  confirmed: "fill-map-confirmed stroke-map-confirmed",
  rejected: "stroke-map-rejected",
}

const PULSE_COLOR: Record<ReviewStatus, string> = {
  pending_review: "border-map-pending",
  confirmed: "border-map-confirmed",
  rejected: "border-map-rejected",
}

function StatusSymbol({ status }: { status: ReviewStatus }) {
  const path = STATUS_SYMBOL_PATH[status]
  const filled = STATUS_SYMBOL_FILLED[status]
  return (
    <svg aria-hidden viewBox="0 0 24 24" className="size-5 overflow-visible">
      <path
        d={path}
        className="fill-map-halo stroke-map-halo"
        strokeWidth={7.2}
        strokeLinejoin="round"
      />
      <path
        d={path}
        className={cn(SYMBOL_COLOR[status], !filled && "fill-map-halo/60")}
        strokeWidth={2.4}
        strokeLinejoin="round"
      />
    </svg>
  )
}

function AccessBadge({ state }: { state: AccessState }) {
  return (
    <svg
      aria-hidden
      data-testid="access-badge"
      viewBox="0 0 12 12"
      className="pointer-events-none absolute -right-2 -bottom-2 size-3 overflow-visible"
    >
      <rect
        x="0"
        y="0"
        width="12"
        height="12"
        rx="1"
        className="fill-map-halo"
      />
      <path
        d={ACCESS_GLYPH_PATH[state]}
        fill="none"
        className={ACCESS_MAP_STROKE[state]}
        strokeWidth={1.5}
        strokeLinecap="round"
      />
    </svg>
  )
}

function SelectionReticle() {
  return (
    <svg
      aria-hidden
      viewBox="0 0 52 52"
      className="pointer-events-none absolute top-1/2 left-1/2 size-[52px] -translate-x-1/2 -translate-y-1/2 overflow-visible stroke-map-reticle"
      fill="none"
      strokeWidth={1.5}
    >
      <path d="M6 14V6h8M38 6h8v8M46 38v8h-8M14 46H6v-8" />
      <path d="M0 26h6M46 26h6M26 0v6M26 46v6" />
    </svg>
  )
}

type MapMarkerProps = {
  cluster: MarkerCluster
  x: number
  containerWidth: number
  selected: boolean
  pulsing: boolean
  onSelect: (candidateKey: string) => void
  onPulseEnd: () => void
}

export function MapMarker({
  cluster,
  x,
  containerWidth,
  selected,
  pulsing,
  onSelect,
  onPulseEnd,
}: MapMarkerProps) {
  const { lead } = cluster
  const label = clusterLabel(cluster)
  const labelOffset = (selected ? RETICLE_PX : MARKER_PX) / 2 + LABEL_GAP_PX
  const labelOnLeft =
    containerWidth > 0 && x + labelOffset + LABEL_ESTIMATE_PX > containerWidth
  const statusName = STATUS_NAME[lead.status]
  const access = clusterAccess(cluster)
  const accessName = access
    ? `, access ${ACCESS_STATE_NAME[access].toLowerCase()}`
    : ""
  return (
    <div
      data-marker={lead.key}
      data-pulsing={pulsing || undefined}
      className={cn(
        "pointer-events-none relative size-5",
        isClusterDimmed(cluster) && !selected && "opacity-50"
      )}
    >
      {selected && <SelectionReticle />}
      {pulsing && (
        <m.span
          aria-hidden
          className={cn(
            "pointer-events-none absolute inset-0 rounded-full border-2",
            PULSE_COLOR[lead.status]
          )}
          initial={{ scale: PULSE.scaleFrom, opacity: PULSE.opacityFrom }}
          animate={{ scale: PULSE.scaleTo, opacity: 0 }}
          transition={{ duration: PULSE.durationS, ease: "easeOut" }}
          onAnimationComplete={onPulseEnd}
        />
      )}
      <Button
        type="button"
        variant="ghost"
        size="icon-xs"
        onClick={() => onSelect(lead.key)}
        aria-label={`Detection ${label}, ${statusName}${accessName}`}
        aria-current={selected ? "true" : undefined}
        className="pointer-events-auto size-5 rounded-none p-0 hover:bg-transparent focus-visible:ring-0 focus-visible:outline-1 focus-visible:outline-map-reticle active:not-aria-[haspopup]:translate-y-0 dark:hover:bg-transparent"
      >
        <StatusSymbol status={lead.status} />
      </Button>
      {access && <AccessBadge state={access} />}
      <span
        aria-hidden
        className="pointer-events-none absolute top-1/2 rounded-xs bg-map-halo/75 px-1 py-0.5 text-[13px] leading-4 whitespace-nowrap text-ops-text"
        style={
          labelOnLeft
            ? {
                right: MARKER_PX / 2 + labelOffset,
                transform: "translateY(-50%)",
              }
            : {
                left: MARKER_PX / 2 + labelOffset,
                transform: "translateY(-50%)",
              }
        }
      >
        {label}
      </span>
    </div>
  )
}
