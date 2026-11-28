import type { ReactNode } from "react"

import type { ReviewStatus } from "@/types/api"
import {
  SENSOR_GLYPH_PATH,
  SENSOR_KIND_NAME,
  SENSOR_KIND_ORDER,
  STATUS_NAME,
  STATUS_SYMBOL_FILLED,
  STATUS_SYMBOL_PATH,
} from "@/utils/symbols"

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

export function MapLegend({ resolution, showHeat }: MapLegendProps) {
  return (
    <section
      aria-label="Map legend"
      className="flex w-[272px] flex-col gap-2 rounded-xs border border-hairline-strong bg-surface-0 p-3"
    >
      {showHeat && (
        <>
          <div className="flex flex-col gap-0.5">
            <h3 className="text-sm leading-[17px] font-normal text-text-1">
              Event probability
            </h3>
            <p className="text-[13px] leading-[17px] text-text-2">
              Highest value in each {formatCellArea(resolution)} cell
            </p>
          </div>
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
                  <svg aria-hidden viewBox="0 0 24 24" className="size-2.5">
                    <path
                      d={STATUS_SYMBOL_PATH[status]}
                      className={STATUS_KEY[status]}
                      fill={STATUS_SYMBOL_FILLED[status] ? undefined : "none"}
                      strokeWidth={STATUS_SYMBOL_FILLED[status] ? 0 : 2.5}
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
    </section>
  )
}
