import { AnimatePresence, m } from "framer-motion"
import { ChevronDown, ChevronUp } from "lucide-react"
import { type ReactNode, useState } from "react"

import { Button } from "@/components/ui/button"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { DURATION, productive, productiveExit } from "@/lib/motion"
import { cn } from "@/lib/utils"
import type { ReviewStatus } from "@/types/api"
import {
  SENSOR_GLYPH_PATH,
  SENSOR_KIND_NAME,
  SENSOR_KIND_ORDER,
  STATUS_NAME,
  STATUS_SYMBOL_FILLED,
  STATUS_SYMBOL_PATH,
} from "@/utils/symbols"

import { useLegendCollapsed } from "../hooks/use-legend-collapsed"
import {
  formatCellArea,
  HEAT_CLASS_LABELS,
  HEAT_CLASS_OPACITY,
  HEAT_CLASSES,
  type HeatClass,
} from "../utils/h3-aggregation"

const HEAT_FILL: Record<HeatClass, string> = {
  1: "fill-heat-1",
  2: "fill-heat-2",
  3: "fill-heat-3",
  4: "fill-heat-4",
  5: "fill-heat-5",
}

const STATUS_KEY: Record<ReviewStatus, string> = {
  pending_review: "stroke-map-pending",
  confirmed: "fill-map-confirmed",
  rejected: "stroke-map-rejected",
}

const STATUSES: ReviewStatus[] = ["pending_review", "confirmed", "rejected"]

const SWATCH_HEX = "M0.8 8 4.4 1.76H11.6L15.2 8 11.6 14.23H4.4Z"

function KeyRow({ glyph, label }: { glyph: ReactNode; label: string }) {
  return (
    <li className="flex h-4 items-center gap-1.5 text-[13px] leading-4 whitespace-nowrap text-text-2">
      {glyph}
      {label}
    </li>
  )
}

type MapLegendProps = {
  resolution: number
  showHeat: boolean
}

const HEAT_TITLE = "Event probability"
const KEY_TITLE = "Map key"

function LegendToggle({
  collapsed,
  onToggle,
}: {
  collapsed: boolean
  onToggle: () => void
}) {
  const Chevron = collapsed ? ChevronUp : ChevronDown
  return (
    <Button
      variant="ghost"
      size="icon-xs"
      aria-label={collapsed ? "Show legend" : "Hide legend"}
      aria-expanded={!collapsed}
      onClick={onToggle}
      className="size-5 rounded-[2px] text-text-2 hover:bg-surface-3 hover:text-text-1 aria-expanded:bg-transparent aria-expanded:text-text-2 dark:hover:bg-surface-3"
    >
      <Chevron aria-hidden className="size-3" strokeWidth={1.5} />
    </Button>
  )
}

export function MapLegend({ resolution, showHeat }: MapLegendProps) {
  const [collapsed, setCollapsed] = useLegendCollapsed()
  const [compact, setCompact] = useState(collapsed)
  const reduceMotion = useShouldReduceMotion()
  const enter = reduceMotion ? { duration: 0 } : productive(DURATION.fast)
  const exit = reduceMotion ? { duration: 0 } : productiveExit(DURATION.fast)

  const toggle = () => {
    if (collapsed) setCompact(false)
    setCollapsed(!collapsed)
  }

  return (
    <section
      aria-label="Map legend"
      data-state={collapsed ? "collapsed" : "expanded"}
      className={cn(
        "flex flex-col rounded-xs border border-hairline-strong bg-surface-0",
        compact ? "w-auto px-2 py-1" : "w-[272px] p-3"
      )}
    >
      <div className="flex items-center justify-between gap-2">
        <h3 className="text-sm leading-[17px] font-normal whitespace-nowrap text-text-1">
          {showHeat ? HEAT_TITLE : KEY_TITLE}
        </h3>
        <LegendToggle collapsed={collapsed} onToggle={toggle} />
      </div>
      <AnimatePresence initial={false} onExitComplete={() => setCompact(true)}>
        {!collapsed && (
          <m.div
            key="legend-body"
            initial={{ height: 0 }}
            animate={{ height: "auto", transition: enter }}
            exit={{ height: 0, transition: exit }}
            className="overflow-hidden"
          >
            <div
              className={cn(
                "flex flex-col gap-2",
                showHeat ? "pt-0.5" : "pt-2"
              )}
            >
              {showHeat && (
                <>
                  <p className="text-[13px] leading-[17px] text-text-2">
                    Highest value in each {formatCellArea(resolution)} cell
                  </p>
                  <ul className="flex items-start justify-between">
                    {HEAT_CLASSES.map((heatClass) => (
                      <li
                        key={heatClass}
                        className="flex flex-col items-center gap-1 text-[13px] leading-[15px] text-text-2"
                      >
                        <svg
                          aria-hidden
                          viewBox="0 0 16 16"
                          className="size-4 bg-heat-legend"
                        >
                          <path
                            d={SWATCH_HEX}
                            className={HEAT_FILL[heatClass]}
                            fillOpacity={HEAT_CLASS_OPACITY[heatClass - 1]}
                          />
                        </svg>
                        {HEAT_CLASS_LABELS[heatClass - 1]}
                      </li>
                    ))}
                  </ul>
                  <div className="h-px bg-hairline" />
                </>
              )}
              <div className="flex gap-3">
                <ul
                  aria-label="Status"
                  className="flex min-w-0 flex-1 flex-col gap-1.5"
                >
                  {STATUSES.map((status) => (
                    <KeyRow
                      key={status}
                      label={STATUS_NAME[status]}
                      glyph={
                        <span
                          data-testid="status-key-chip"
                          className="flex size-3 shrink-0 items-center justify-center rounded-xs bg-map-halo"
                        >
                          <svg
                            aria-hidden
                            viewBox="0 0 24 24"
                            className="size-2.5"
                          >
                            <path
                              d={STATUS_SYMBOL_PATH[status]}
                              className={STATUS_KEY[status]}
                              fill={
                                STATUS_SYMBOL_FILLED[status]
                                  ? undefined
                                  : "none"
                              }
                              strokeWidth={
                                STATUS_SYMBOL_FILLED[status] ? 0 : 2.5
                              }
                            />
                          </svg>
                        </span>
                      }
                    />
                  ))}
                </ul>
                <ul
                  aria-label="Sensors"
                  className="flex min-w-[107px] shrink-0 flex-col gap-1.5"
                >
                  {SENSOR_KIND_ORDER.map((kind) => (
                    <KeyRow
                      key={kind}
                      label={SENSOR_KIND_NAME[kind]}
                      glyph={
                        <svg
                          aria-hidden
                          viewBox="0 0 12 12"
                          className="size-3 shrink-0"
                        >
                          <path
                            d={SENSOR_GLYPH_PATH[kind]}
                            fill="none"
                            className="stroke-text-2"
                            strokeWidth={1.25}
                          />
                        </svg>
                      }
                    />
                  ))}
                </ul>
              </div>
            </div>
          </m.div>
        )}
      </AnimatePresence>
    </section>
  )
}
