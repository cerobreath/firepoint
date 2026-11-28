import { Layers, LocateFixed, Minus, Plus } from "lucide-react"
import type { ComponentProps } from "react"

import { Button } from "@/components/ui/button"
import { cn } from "@/lib/utils"

function RailButton({ className, ...props }: ComponentProps<typeof Button>) {
  return (
    <Button
      type="button"
      variant="ghost"
      size="icon"
      className={cn(
        "size-8 rounded-none border-b border-hairline-strong text-text-1 last:border-b-0 hover:bg-surface-3 hover:text-text-1 focus-visible:ring-0 focus-visible:outline-1 focus-visible:-outline-offset-1 focus-visible:outline-primary active:not-aria-[haspopup]:translate-y-0 aria-pressed:bg-surface-3 dark:hover:bg-surface-3 [&_svg:not([class*='size-'])]:size-3.5",
        className
      )}
      {...props}
    />
  )
}

type MapZoomRailProps = {
  onZoomIn: () => void
  onZoomOut: () => void
  onLocate: () => void
  canLocate: boolean
  legendVisible: boolean
  onLegendVisibleChange: (visible: boolean) => void
}

export function MapZoomRail({
  onZoomIn,
  onZoomOut,
  onLocate,
  canLocate,
  legendVisible,
  onLegendVisibleChange,
}: MapZoomRailProps) {
  return (
    <div className="flex w-[34px] flex-col rounded-xs border border-hairline-strong bg-surface-0">
      <RailButton aria-label="Zoom in" onClick={onZoomIn}>
        <Plus strokeWidth={1.5} />
      </RailButton>
      <RailButton aria-label="Zoom out" onClick={onZoomOut}>
        <Minus strokeWidth={1.5} />
      </RailButton>
      <RailButton
        aria-label="Locate selected detection"
        onClick={onLocate}
        disabled={!canLocate}
      >
        <LocateFixed strokeWidth={1.5} />
      </RailButton>
      <RailButton
        aria-label="Legend"
        aria-pressed={legendVisible}
        onClick={() => onLegendVisibleChange(!legendVisible)}
      >
        <Layers strokeWidth={1.5} />
      </RailButton>
    </div>
  )
}
