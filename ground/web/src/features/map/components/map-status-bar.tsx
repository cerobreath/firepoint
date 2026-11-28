import { ChevronDown } from "lucide-react"

import { Button } from "@/components/ui/button"
import {
  DropdownMenu,
  DropdownMenuContent,
  DropdownMenuRadioGroup,
  DropdownMenuRadioItem,
  DropdownMenuTrigger,
} from "@/components/ui/dropdown-menu"
import {
  COORDINATE_FORMATS,
  type CoordinateFormat,
  formatCoordinate,
  isCoordinateFormat,
} from "@/utils/coordinates"

import type { ScaleBar } from "../utils/scale-bar"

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
      <DropdownMenu>
        <DropdownMenuTrigger asChild>
          <Button
            type="button"
            variant="outline"
            size="xs"
            aria-label={`Coordinate format ${format}`}
            className="h-[18px] gap-0.5 rounded-xs border-hairline bg-transparent px-1 text-[13px] leading-4 font-normal text-text-2 dark:bg-transparent [&_svg:not([class*='size-'])]:size-3"
          >
            {format}
            <ChevronDown aria-hidden />
          </Button>
        </DropdownMenuTrigger>
        <DropdownMenuContent align="start" side="top" className="min-w-24">
          <DropdownMenuRadioGroup
            value={format}
            onValueChange={(value) => {
              if (isCoordinateFormat(value)) onFormatChange(value)
            }}
          >
            {COORDINATE_FORMATS.map((option) => (
              <DropdownMenuRadioItem key={option} value={option}>
                {option}
              </DropdownMenuRadioItem>
            ))}
          </DropdownMenuRadioGroup>
        </DropdownMenuContent>
      </DropdownMenu>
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
