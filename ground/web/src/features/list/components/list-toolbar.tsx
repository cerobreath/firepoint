import { useId } from "react"

import { Label } from "@/components/ui/label"
import { Separator } from "@/components/ui/separator"
import { Switch } from "@/components/ui/switch"
import { Tabs, TabsList, TabsTrigger } from "@/components/ui/tabs"
import { ToggleGroup, ToggleGroupItem } from "@/components/ui/toggle-group"
import {
  Tooltip,
  TooltipContent,
  TooltipTrigger,
} from "@/components/ui/tooltip"

import {
  LIST_TABS,
  type ListTab,
  parseSensors,
  parseTab,
  SENSOR_FILTERS,
  type SensorFilter,
} from "../utils/list-params"
import type { TabCounts } from "../utils/list-rows"

import { SensorGlyph } from "./sensor-glyph"

const TAB_LABEL: Record<ListTab, string> = {
  pending_review: "To review",
  all: "All",
  confirmed: "Confirmed",
  rejected: "Rejected",
}

const SENSOR_LABEL: Record<SensorFilter, string> = {
  radar: "Radar",
  optical: "Optical",
  thermal: "Thermal",
  ground: "Ground",
}

export const NO_MAP_VIEW_HINT =
  "Open the map first: this filter uses the area last shown there"

type InMapViewSwitchProps = {
  checked: boolean
  available: boolean
  onCheckedChange: (checked: boolean) => void
}

function InMapViewSwitch({
  checked,
  available,
  onCheckedChange,
}: InMapViewSwitchProps) {
  const id = useId()
  const control = (
    <span className="flex items-center gap-2">
      <Switch
        id={id}
        size="sm"
        checked={checked && available}
        disabled={!available}
        onCheckedChange={onCheckedChange}
        className="h-4 w-7 border-hairline-strong px-px data-checked:border-primary data-unchecked:bg-transparent dark:data-unchecked:bg-transparent [&_[data-slot=switch-thumb]]:bg-text-2 data-checked:[&_[data-slot=switch-thumb]]:bg-accent-ink"
      />
      <Label
        htmlFor={id}
        className="text-[14px] leading-[17px] font-normal text-text-1"
      >
        In map view
      </Label>
    </span>
  )
  if (available) return control
  return (
    <Tooltip>
      <TooltipTrigger asChild>
        <span tabIndex={0} aria-describedby={`${id}-hint`}>
          {control}
        </span>
      </TooltipTrigger>
      <TooltipContent id={`${id}-hint`} side="bottom">
        {NO_MAP_VIEW_HINT}
      </TooltipContent>
    </Tooltip>
  )
}

type ListToolbarProps = {
  tab: ListTab
  counts: TabCounts | null
  sensors: readonly SensorFilter[]
  inMapView: boolean
  mapViewAvailable: boolean
  onTabChange: (tab: ListTab) => void
  onSensorsChange: (sensors: SensorFilter[]) => void
  onInMapViewChange: (on: boolean) => void
}

export function ListToolbar({
  tab,
  counts,
  sensors,
  inMapView,
  mapViewAvailable,
  onTabChange,
  onSensorsChange,
  onInMapViewChange,
}: ListToolbarProps) {
  return (
    <div className="flex h-12 shrink-0 items-center border-b border-hairline bg-surface-1 px-4">
      <Tabs
        value={tab}
        onValueChange={(value) => onTabChange(parseTab(value))}
        className="h-full gap-0"
      >
        <TabsList
          variant="line"
          aria-label="Review status"
          className="h-full gap-5 rounded-none p-0 group-data-horizontal/tabs:h-full"
        >
          {LIST_TABS.map((value) => (
            <TabsTrigger
              key={value}
              value={value}
              className="h-full flex-none gap-1.5 rounded-none border-0 px-0 py-0 text-[14px] leading-[17px] font-normal text-text-2 after:bg-primary group-data-horizontal/tabs:after:bottom-0 hover:text-text-1 focus-visible:ring-0 focus-visible:outline-none focus-visible:after:opacity-100 dark:text-text-2 dark:hover:text-text-1 data-active:text-text-1 dark:data-active:text-text-1"
            >
              {TAB_LABEL[value]}
              {counts && (
                <span className="text-xs leading-[15px] text-text-2 tabular-nums">
                  {counts[value]}
                </span>
              )}
            </TabsTrigger>
          ))}
        </TabsList>
      </Tabs>
      <Separator orientation="vertical" className="mx-4 h-5 bg-hairline" />
      <ToggleGroup
        type="multiple"
        aria-label="Sensors"
        spacing={2}
        value={[...sensors]}
        onValueChange={(values) =>
          onSensorsChange(parseSensors(values.join(",")))
        }
      >
        {SENSOR_FILTERS.map((sensor) => (
          <ToggleGroupItem
            key={sensor}
            value={sensor}
            variant="outline"
            size="sm"
            className="h-7 gap-1.5 rounded-xs border-hairline px-2.5 text-[13px] leading-4 font-normal text-text-2 hover:bg-surface-2 hover:text-text-1 data-[state=on]:border-hairline-strong data-[state=on]:bg-surface-3 data-[state=on]:text-text-1"
          >
            <SensorGlyph sensor={sensor} />
            {SENSOR_LABEL[sensor]}
          </ToggleGroupItem>
        ))}
      </ToggleGroup>
      <div className="ml-auto">
        <InMapViewSwitch
          checked={inMapView}
          available={mapViewAvailable}
          onCheckedChange={onInMapViewChange}
        />
      </div>
    </div>
  )
}
