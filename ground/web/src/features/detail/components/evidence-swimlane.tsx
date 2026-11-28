import type { Evidence } from "@/types/api"

import {
  kindLabel,
  LANE_LABEL,
  LANE_OF_SENSOR,
  LANE_ORDER,
} from "../utils/evidence-format"
import { formatObservedAt, timelineScale } from "../utils/timeline"

import { SensorGlyph } from "./glyphs"

const asPercent = (fraction: number) => `${(fraction * 100).toFixed(3)}%`

export function EvidenceSwimlane({ evidence }: { evidence: Evidence[] }) {
  const scale = timelineScale(evidence)
  if (!scale) return null
  const lanes = LANE_ORDER.filter((lane) =>
    evidence.some((item) => LANE_OF_SENSOR[item.sensor] === lane)
  )
  const labelledTicks = scale.ticks.filter(
    (tick, index) => tick.label !== null || index === scale.ticks.length - 1
  )
  return (
    <figure aria-label="Evidence timeline" className="flex flex-col">
      {lanes.map((lane) => (
        <div key={lane} className="flex h-6 items-center">
          <span className="w-14 shrink-0 text-[13px] leading-[17px] text-text-2">
            {LANE_LABEL[lane]}
          </span>
          <ul
            aria-label={`${LANE_LABEL[lane]} observations`}
            className="relative h-6 flex-1"
          >
            <li
              aria-hidden
              className="absolute inset-x-0 top-1/2 h-px bg-hairline"
            />
            {evidence
              .filter((item) => LANE_OF_SENSOR[item.sensor] === lane)
              .map((item) => (
                <li
                  key={item.evidence_id}
                  title={`${kindLabel(item)} · ${formatObservedAt(item.observed_at)}`}
                  className="absolute top-1/2 flex size-3.5 -translate-x-1/2 -translate-y-1/2 items-center justify-center"
                  style={{ left: asPercent(scale.position(item.observed_at)) }}
                >
                  <SensorGlyph lane={lane} />
                  <span className="sr-only">
                    {kindLabel(item)}, {formatObservedAt(item.observed_at)}
                  </span>
                </li>
              ))}
          </ul>
        </div>
      ))}
      <div className="mt-1 flex">
        <span className="w-14 shrink-0" />
        <div
          aria-hidden
          className="relative h-5 flex-1 border-t border-hairline-strong"
        >
          {labelledTicks.map((tick) => {
            const left = asPercent(
              (tick.at - scale.start) / (scale.end - scale.start)
            )
            return (
              <div key={tick.at}>
                <span
                  className="absolute top-0 h-1 w-px bg-hairline-strong"
                  style={{ left }}
                />
                {tick.label && (
                  <span
                    className="absolute top-1 pl-[3px] text-xs leading-4 whitespace-nowrap text-text-2"
                    style={{ left }}
                  >
                    {tick.label}
                  </span>
                )}
              </div>
            )
          })}
        </div>
      </div>
    </figure>
  )
}
