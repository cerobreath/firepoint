import { AnimatePresence, m, type Transition } from "framer-motion"
import { ChevronDown } from "lucide-react"
import { type ReactNode, useState } from "react"

import { Button } from "@/components/ui/button"
import { useShouldReduceMotion } from "@/hooks/use-should-reduce-motion"
import { DURATION, productive, productiveExit } from "@/lib/motion"
import { cn } from "@/lib/utils"
import type { ReviewStatus } from "@/types/api"
import {
  ACCESS_GLYPH_PATH,
  ACCESS_MAP_STROKE,
  ACCESS_STATE_NAME,
  ACCESS_STATE_ORDER,
} from "@/utils/passability"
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

type LegendHeaderProps = {
  title: string
  collapsed: boolean
  onToggle: () => void
  turn: Transition
}

function LegendHeader({ title, collapsed, onToggle, turn }: LegendHeaderProps) {
  return (
    <h3 className="text-sm leading-[17px] font-normal">
      <Button
        variant="ghost"
        aria-expanded={!collapsed}
        onClick={onToggle}
        className="h-7 w-full cursor-pointer justify-between gap-2 rounded-none pr-2 pl-3 text-sm leading-[17px] font-normal whitespace-nowrap text-text-1 hover:bg-surface-3 hover:text-text-1 aria-expanded:bg-transparent aria-expanded:text-text-1 aria-expanded:hover:bg-surface-3 dark:hover:bg-surface-3"
      >
        <span>
          {title}
          <span className="sr-only">
            {collapsed ? ", show legend" : ", hide legend"}
          </span>
        </span>
        <m.span
          aria-hidden
          className="flex text-text-2"
          initial={false}
          animate={{ rotate: collapsed ? 180 : 0 }}
          transition={turn}
        >
          <ChevronDown className="size-4" strokeWidth={1.5} />
        </m.span>
      </Button>
    </h3>
  )
}

export function MapLegend({ resolution, showHeat }: MapLegendProps) {
  const [collapsed, setCollapsed] = useLegendCollapsed()
  const [compact, setCompact] = useState(collapsed)
  const reduceMotion = useShouldReduceMotion()
  const enter: Transition = reduceMotion
    ? { duration: 0 }
    : productive(DURATION.fast)
  const exit: Transition = reduceMotion
    ? { duration: 0 }
    : productiveExit(DURATION.fast)

  const toggle = () => {
    if (collapsed) setCompact(false)
    setCollapsed(!collapsed)
  }

  return (
    <section
      aria-label="Map legend"
      data-state={collapsed ? "collapsed" : "expanded"}
      className={cn(
        "flex flex-col overflow-hidden rounded-xs border border-hairline-strong bg-surface-0",
        compact ? "w-auto" : "w-[272px]"
      )}
    >
      <LegendHeader
        title={showHeat ? HEAT_TITLE : KEY_TITLE}
        collapsed={collapsed}
        onToggle={toggle}
        turn={enter}
      />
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
                "flex flex-col gap-2 px-3 pb-3",
                showHeat ? "pt-0" : "pt-1"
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
              <div className="h-px bg-hairline" />
              <div className="flex gap-3">
                <ul
                  aria-label="Access route"
                  className="flex min-w-0 flex-1 flex-col gap-1.5"
                >
                  {ACCESS_STATE_ORDER.map((state) => (
                    <KeyRow
                      key={state}
                      label={ACCESS_STATE_NAME[state]}
                      glyph={
                        <span className="flex size-3 shrink-0 items-center justify-center rounded-xs bg-map-halo">
                          <svg
                            aria-hidden
                            viewBox="0 0 12 12"
                            className="size-2.5"
                          >
                            <path
                              d={ACCESS_GLYPH_PATH[state]}
                              fill="none"
                              className={ACCESS_MAP_STROKE[state]}
                              strokeWidth={1.5}
                              strokeLinecap="round"
                            />
                          </svg>
                        </span>
                      }
                    />
                  ))}
                </ul>
                <ul
                  aria-label="Sites"
                  className="flex min-w-[107px] shrink-0 flex-col gap-1.5"
                >
                  <KeyRow
                    label="Designated site"
                    glyph={
                      <svg
                        aria-hidden
                        viewBox="0 0 12 12"
                        className="size-3 shrink-0"
                      >
                        <path
                          d="M2 2h8v8H2ZM6 4v4M4 6h4"
                          fill="none"
                          className="stroke-text-2"
                          strokeWidth={1.25}
                        />
                      </svg>
                    }
                  />
                </ul>
              </div>
            </div>
          </m.div>
        )}
      </AnimatePresence>
    </section>
  )
}
