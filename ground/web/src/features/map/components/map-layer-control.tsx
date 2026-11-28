import { Label } from "@/components/ui/label"
import { Switch } from "@/components/ui/switch"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"

import {
  BASEMAP_LABEL,
  BASEMAPS,
  type Basemap,
  isBasemap,
} from "../utils/map-style"

type MapLayerControlProps = {
  basemap: Basemap
  onBasemapChange: (basemap: Basemap) => void
  showHeat: boolean
  onShowHeatChange: (show: boolean) => void
}

export function MapLayerControl({
  basemap,
  onBasemapChange,
  showHeat,
  onShowHeatChange,
}: MapLayerControlProps) {
  return (
    <div className="flex h-8 items-center gap-2 rounded-xs border border-hairline-strong bg-surface-0 pr-3 pl-1">
      <ToggleGroup
        type="single"
        value={basemap}
        onValueChange={(value) => {
          if (isBasemap(value)) onBasemapChange(value)
        }}
        aria-label="Basemap"
        className="gap-0.5"
      >
        {BASEMAPS.map((option) => (
          <ToggleGroupItem
            key={option}
            value={option}
            className="h-6 min-w-0 rounded-xs px-2.5 text-sm leading-[17px] font-normal text-text-2 hover:bg-surface-3 hover:text-text-1 data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
          >
            {BASEMAP_LABEL[option]}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <div aria-hidden className="h-4 w-px bg-hairline-strong" />
      <div className="flex items-center gap-2">
        <Switch
          id="map-probability"
          checked={showHeat}
          onCheckedChange={onShowHeatChange}
        />
        <Label
          htmlFor="map-probability"
          className="text-sm leading-[17px] font-normal text-text-1"
        >
          Probability
        </Label>
      </div>
    </div>
  )
}
