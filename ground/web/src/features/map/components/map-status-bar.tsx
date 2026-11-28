import { type CoordinateFormat, formatCoordinate } from "@/utils/coordinates"

import type { ScaleBar } from "../utils/scale-bar"

import { CoordinateFormatMenu } from "./coordinate-format-menu"

type MapStatusBarProps = {
  position: { lng: number; lat: number } | null
  format: CoordinateFormat
  onFormatChange: (format: CoordinateFormat) => void
  scale: ScaleBar
}

export function MapStatusBar({
  position,
  format,
  onFormatChange,
  scale,
}: MapStatusBarProps) {
  return (
    <div className="flex h-7 items-center gap-3 border-t border-hairline bg-surface-0 px-3 text-[13px] leading-[15px] text-text-2">
      <output aria-label="Cursor position" className="tabular-nums">
        {position ? formatCoordinate(format, position.lng, position.lat) : ""}
      </output>
      <CoordinateFormatMenu format={format} onFormatChange={onFormatChange} />
      <div className="flex items-center gap-1.5">
        <svg
          aria-hidden
          width={scale.widthPx}
          height={8}
          className="stroke-text-2"
          fill="none"
        >
          <path d={`M0.5 1.5V7.5H${scale.widthPx - 0.5}V1.5`} />
        </svg>
        <span>
          <span className="sr-only">Scale </span>
          {scale.label}
        </span>
      </div>
    </div>
  )
}
